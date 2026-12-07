"""额度服务：发放、扣次、余额汇总与过期处理。

核心规则（已与业务确认）：
- 余额不维护第二份账户表，直接汇总有效批次的 remaining_quota；
- 扣次顺序：主套餐 → 加油包 → 赠送/补发，同类型按最早到期优先；
- 每本标书终身只扣 1 次，由 TaskQuotaConsumption.task_id 唯一约束保证幂等。
"""
import logging
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.utils import timezone

from billing.models import QuotaGrant, QuotaTransaction, TaskQuotaConsumption
from billing.services import QuotaInsufficientError

logger = logging.getLogger(__name__)

SOURCE_PRIORITY = {
    QuotaGrant.SOURCE_MAIN: 0,
    QuotaGrant.SOURCE_ADDON: 1,
}

DEFAULT_PRIORITY = 2


def _priority_expression():
    return Case(
        *[
            When(source=source, then=Value(priority))
            for source, priority in SOURCE_PRIORITY.items()
        ],
        default=Value(DEFAULT_PRIORITY),
        output_field=IntegerField(),
    )


def available_grants(user, now=None, lock=False):
    """返回当前可用额度批次，按扣次优先级排序。"""
    now = now or timezone.now()
    queryset = QuotaGrant.objects.filter(
        user=user, is_expired=False, remaining_quota__gt=0
    ).filter(Q(expire_time__isnull=True) | Q(expire_time__gt=now))
    queryset = queryset.annotate(source_priority=_priority_expression()).order_by(
        "source_priority", "expire_time", "id"
    )
    if lock:
        queryset = queryset.select_for_update()
    return queryset


def build_dedup_key(source, user, order=None):
    if order is not None:
        return f"order:{order.order_no}"
    return f"{source}:{user.id}"


def write_transaction(
    user,
    grant,
    transaction_type,
    change_quota,
    order=None,
    task_id=None,
    biz_no=None,
    remark=None,
):
    """写一条额度流水。调用方负责保证 grant.remaining_quota 已是最新值。"""
    return QuotaTransaction.objects.create(
        user=user,
        grant=grant,
        order=order,
        transaction_type=transaction_type,
        change_quota=change_quota,
        balance_after=grant.remaining_quota if grant is not None else 0,
        task_id=task_id,
        biz_no=biz_no,
        remark=remark,
    )


def grant_quota(
    user,
    source,
    quota,
    valid_days=None,
    order=None,
    dedup_key=None,
    start_time=None,
    expire_time=None,
    remark=None,
):
    """发放额度批次 + 流水，返回 (grant, created)。dedup_key 保证重复调用只发一次。"""
    quota = int(quota or 0)
    if quota <= 0:
        raise ValueError("发放次数必须大于 0")
    start_time = start_time or timezone.now()
    if expire_time is None and valid_days:
        expire_time = start_time + timedelta(days=int(valid_days))
    # 管理员补发每次都算新批次，不做去重；其余来源用来源+用户/订单做幂等键
    key = dedup_key
    if key is None and source != QuotaGrant.SOURCE_ADMIN:
        key = build_dedup_key(source, user, order)

    try:
        with transaction.atomic():
            # key 为 None 表示不做幂等（管理员补发），此时不能按 dedup_key=None 查询：
            # 那会命中 “dedup_key IS NULL” 的历史批次，导致后续补发全部被吞
            if key is not None:
                existing = QuotaGrant.objects.filter(dedup_key=key).first()
                if existing is not None:
                    return existing, False
            grant = QuotaGrant.objects.create(
                user=user,
                source=source,
                order=order,
                dedup_key=key,
                total_quota=quota,
                used_quota=0,
                remaining_quota=quota,
                start_time=start_time,
                expire_time=expire_time,
            )
            write_transaction(
                user,
                grant,
                QuotaTransaction.TYPE_GRANT,
                quota,
                order=order,
                biz_no=key,
                remark=remark or f"发放 {quota} 次（{source}）",
            )
            return grant, True
    except IntegrityError:
        # 并发发放：唯一键冲突说明已有人发放成功
        existing = QuotaGrant.objects.filter(dedup_key=key).first() if key is not None else None
        if existing is not None:
            return existing, False
        raise


def _first_available_grant_for_update(user, now):
    return available_grants(user, now=now, lock=True).first()


def consume_quota_for_task(user, task_id, task_title=None):
    """任务扣次。已存在扣次记录直接放行；否则扣 1 次并建唯一记录。

    返回 (consumption, created)。余额不足抛 QuotaInsufficientError。
    """
    now = timezone.now()
    with transaction.atomic():
        existing = (
            TaskQuotaConsumption.objects.select_for_update()
            .filter(task_id=task_id)
            .first()
        )
        if existing is not None:
            return existing, False

        try:
            with transaction.atomic():
                grant = _first_available_grant_for_update(user, now)
                if grant is None:
                    raise QuotaInsufficientError()

                grant.remaining_quota -= 1
                grant.used_quota += 1
                grant.save(update_fields=["remaining_quota", "used_quota", "update_datetime"])

                quota_tx = write_transaction(
                    user,
                    grant,
                    QuotaTransaction.TYPE_CONSUME,
                    -1,
                    task_id=task_id,
                    biz_no=f"task:{task_id}",
                    remark="首次生成正文扣次",
                )
                consumption = TaskQuotaConsumption.objects.create(
                    task_id=task_id,
                    user=user,
                    grant=grant,
                    transaction=quota_tx,
                    quota_used=1,
                    task_title=task_title,
                )
                return consumption, True
        except IntegrityError:
            # 并发双击/多标签页：另一个请求已建立扣次记录，本次扣减随保存点回滚
            existing = TaskQuotaConsumption.objects.filter(task_id=task_id).first()
            if existing is not None:
                return existing, False
            raise


def has_consumed_task(task_id):
    return TaskQuotaConsumption.objects.filter(task_id=task_id).exists()


def has_consumed_order(order):
    """订单额度是否已被任务消费（决定能否直接整单退款）。"""
    return TaskQuotaConsumption.objects.filter(grant__order=order).exists()


def expire_grants(now=None):
    """把已过期但仍有剩余的批次归零并写流水，返回处理批次数。"""
    now = now or timezone.now()
    grant_ids = list(
        QuotaGrant.objects.filter(
            is_expired=False,
            expire_time__isnull=False,
            expire_time__lte=now,
            remaining_quota__gt=0,
        ).values_list("id", flat=True)
    )
    expired = 0
    for grant_id in grant_ids:
        with transaction.atomic():
            grant = (
                QuotaGrant.objects.select_for_update()
                .filter(id=grant_id, is_expired=False)
                .first()
            )
            if grant is None or grant.remaining_quota <= 0:
                continue
            if grant.expire_time is not None and grant.expire_time > now:
                continue
            remaining = grant.remaining_quota
            grant.remaining_quota = 0
            grant.is_expired = True
            grant.save(update_fields=["remaining_quota", "is_expired", "update_datetime"])
            write_transaction(
                grant.user,
                grant,
                QuotaTransaction.TYPE_EXPIRE,
                -remaining,
                biz_no=f"grant:{grant.id}",
                remark="额度过期归零",
            )
            expired += 1
    if expired:
        logger.info("额度过期处理完成，共 %s 个批次", expired)
    return expired


def revoke_grant(grant, remark="订单退款撤销额度"):
    """撤销批次剩余额度（退款用），已消费部分不回滚。"""
    with transaction.atomic():
        locked = QuotaGrant.objects.select_for_update().filter(id=grant.id).first()
        if locked is None or locked.remaining_quota <= 0:
            return 0
        remaining = locked.remaining_quota
        locked.remaining_quota = 0
        locked.is_expired = True
        locked.save(update_fields=["remaining_quota", "is_expired", "update_datetime"])
        write_transaction(
            locked.user,
            locked,
            QuotaTransaction.TYPE_REVOKE,
            -remaining,
            order=locked.order,
            biz_no=f"grant:{locked.id}",
            remark=remark,
        )
        return remaining


def member_expire_time(user, now=None):
    """会员到期时间：有效主套餐批次的最晚到期时间。"""
    now = now or timezone.now()
    queryset = QuotaGrant.objects.filter(
        user=user,
        source=QuotaGrant.SOURCE_MAIN,
        is_expired=False,
    ).filter(Q(expire_time__isnull=True) | Q(expire_time__gt=now))
    return (
        queryset.order_by("-expire_time")
        .values_list("expire_time", flat=True)
        .first()
    )


def has_active_main_plan(user, now=None):
    return member_expire_time(user, now=now) is not None or QuotaGrant.objects.filter(
        user=user, source=QuotaGrant.SOURCE_MAIN, is_expired=False, expire_time__isnull=True
    ).exists()


def _fmt_dt(value):
    if not value:
        return None
    try:
        return value.strftime("%Y-%m-%d %H:%M:%S")
    except AttributeError:
        return value


def quota_summary(user):
    """返回余额摘要，供接口与前端会员中心使用。"""
    now = timezone.now()
    grants = list(available_grants(user, now=now))
    total = sum(grant.remaining_quota for grant in grants)
    main_expire = member_expire_time(user, now=now)
    return {
        "total_remaining": total,
        "member_expire_time": _fmt_dt(main_expire),
        "can_buy_addon": main_expire is not None,
        "grants": [
            {
                "id": grant.id,
                "source": grant.source,
                "source_display": grant.get_source_display(),
                "total_quota": grant.total_quota,
                "used_quota": grant.used_quota,
                "remaining_quota": grant.remaining_quota,
                "start_time": _fmt_dt(grant.start_time),
                "expire_time": _fmt_dt(grant.expire_time),
                "order_no": grant.order.order_no if grant.order_id else None,
            }
            for grant in grants
        ],
    }
