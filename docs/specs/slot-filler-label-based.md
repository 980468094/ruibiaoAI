# Spec: 基于标签的槽位填充引擎（label-based slot filler）

> 状态：待实现
> 作者：Claude
> 日期：2026-09-14

## 1. 背景与问题

### 1.1 当前实现

`backend/credit_library/services/slot_filler.py` 的 `fill_simple_slots`：

- **只查 `CompanyInfo` 一张表**，完全忽略人员信息（Staff 表）。
- 只认 `{{placeholder}}` 双花括号语法，用户模板里没有 `{{}}` 就什么都不做。
- `_SIMPLE_SLOT_MAP` 仅映射 9 个字段，连 `CompanyInfo.established_at`（成立时间）都没映射。

### 1.2 用户实际使用方式

用户按**招投标行业标准格式**写模板（GB/T 标准投标文件格式），使用中文标签 + 空行：

```
投 标 人：
单位性质：
地 址：
成立时间： 年 月 日
经营期限：
姓 名： 性 别：
年 龄： 职 务：
系 （投标人名称）的法定代表人。
特此证明。
```

这个模板需要同时用到 **公司信息（CompanyInfo）** 和 **人员信息（Staff）**：

| 模板字段 | 数据来源 | 模型字段 | 当前能否填充 |
|---|---|---|---|
| 投 标 人 | CompanyInfo | `company_name` | ❌（map 有 key 但模板没 `{{}}`） |
| 单位性质 | CompanyInfo | `enterprise_type` | ❌ |
| 地 址 | CompanyInfo | `company_address` | ❌ |
| 成立时间 | CompanyInfo | `established_at` | ❌（map 无 key） |
| 经营期限 | CompanyInfo | `business_term_start/end` | ❌（map 无 key） |
| 姓 名 | Staff（法人） | `Staff.name` | ❌（未查 Staff 表） |
| 性 别 | Staff（法人） | `Staff.gender` | ❌（未查 Staff 表） |
| 年 龄 | Staff（法人） | 从 `id_number` 计算 | ❌（未查 Staff 表） |
| 职 务 | Staff（法人） | `Staff.position` | ❌（未查 Staff 表） |

### 1.3 设计目标

- **用户零额外操作**：按行业习惯写标签，系统自动识别并填充。
- **合并多数据源**：CompanyInfo + Staff（法定代表人），未来可扩展。
- **确定性优先**：标签映射是硬编码的，不依赖 LLM，结果可预测。
- **缺失留空**：数据源没有的字段保留原标签文本，不编造。

## 2. 数据模型

### 2.1 CompanyInfo（已有）

`backend/credit_library/models.py:83`

| 字段 | 类型 | 说明 |
|---|---|---|
| `company_name` | CharField | 企业名称 |
| `legal_person` | CharField | 法人姓名 |
| `established_at` | DateField | 成立时间 |
| `unified_social_credit_code` | CharField | 社会信用代码 |
| `enterprise_type` | CharField | 企业类型（choices=ENTERPRISE_TYPES） |
| `business_term_start` | DateField | 营业期限起 |
| `business_term_end` | DateField | 营业期限止 |
| `registered_capital_10k` | DecimalField | 注册资本（万元） |
| `company_address` | CharField | 企业住所 |
| `registration_authority` | CharField | 登记机关 |
| `bank_name` | CharField | 开户行 |
| `bank_account` | CharField | 开户账号 |
| `business_scope` | TextField | 经营范围 |

### 2.2 Staff（已有）

`backend/credit_library/models.py:166`

| 字段 | 类型 | 说明 |
|---|---|---|
| `name` | CharField | 姓名 |
| `id_number` | CharField | 身份证号（18 位） |
| `gender` | CharField | 性别（choices=GENDER: 1=男/2=女/3=未知） |
| `phone` | CharField | 手机号 |
| `position` | CharField | 职位 |
| `bidder_identity` | CharField | 投标人身份（choices=BIDDER_IDENTITY: 1=员工/2=授权代表/3=法人） |
| `id_card_front` | FK→FileList | 身份证正面 |
| `id_card_back` | FK→FileList | 身份证反面 |

### 3. 实现方案

### 3.1 整体架构

```
用户模板（标签格式）
       │
       ▼
┌─────────────────────────────────┐
│  build_fill_context(task)       │  ← 合并多数据源
│  ├─ CompanyInfo → 公司字段      │
│  └─ Staff(bidder_identity=3)    │  ← 法定代表人
│     → 人员字段 + 年龄(计算)      │
└──────────────┬──────────────────┘
               │ ctx: dict[str, str]
               ▼
┌─────────────────────────────────┐
│  fill_label_slots(template, ctx)│  ← 标签匹配 + 替换
│  ├─ 逐行扫描模板                │
│  ├─ 正则匹配"标签："模式         │
│  ├─ 查 _LABEL_TO_CTX_KEY 映射   │
│  └─ 有值则替换，无值则留空       │
└──────────────┬──────────────────┘
               │
               ▼
       填充后的模板文本
```

### 3.2 新增文件

```
backend/credit_library/services/
├── slot_filler.py          # 保留（兼容旧 {{}} 语法）
├── fill_context.py         # 【新增】构建填充上下文
└── label_mappings.py       # 【新增】标签→上下文 key 映射表
```

### 3.3 `fill_context.py` — 构建统一填充上下文

```python
"""合并 CompanyInfo + Staff(法定代表人) → 统一的填充上下文。"""
from datetime import date
from typing import Optional

from django.apps import apps


def build_fill_context(task) -> dict[str, str]:
    """构建标签填充上下文。返回 {ctx_key: 已格式化的字符串值}。

    数据源：
    - CompanyInfo：公司基本字段
    - Staff（bidder_identity=3）：法定代表人的人员信息

    所有值已格式化为可直接填入模板的字符串。缺失字段不出现在 dict 中（而非填 None）。
    """
    ctx: dict[str, str] = {}

    # ── 1. 公司信息 ──
    company = _get_company(task)
    if company:
        ctx.update(_company_to_ctx(company))

    # ── 2. 法定代表人（Staff 表） ──
    staff = _get_legal_representative(task)
    if staff:
        ctx.update(_staff_to_ctx(staff))

    return ctx


def _get_company(task):
    """从 task.company_id 取资信库对应的 CompanyInfo。"""
    if not task or not getattr(task, "company_id", None):
        return None
    CompanyInfo = apps.get_model("credit_library", "CompanyInfo")
    return CompanyInfo.objects.filter(library_id=task.company_id).first()


def _get_legal_representative(task):
    """取资信库下 bidder_identity=3（法人）的 Staff。"""
    if not task or not getattr(task, "company_id", None):
        return None
    Staff = apps.get_model("credit_library", "Staff")
    return Staff.objects.filter(
        library_id=task.company_id, bidder_identity="3"
    ).first()


def _company_to_ctx(company) -> dict[str, str]:
    """CompanyInfo → 上下文字段。"""
    ctx = {}
    if company.company_name:
        ctx["company_name"] = company.company_name
    if company.unified_social_credit_code:
        ctx["uscc"] = company.unified_social_credit_code
    if company.legal_person:
        ctx["legal_person"] = company.legal_person
    if company.enterprise_type:
        # choices ENTERPRISE_TYPES: ("1","国有企业")...
        ctx["enterprise_type"] = _choice_label(ENTERPRISE_TYPES, company.enterprise_type)
    if company.company_address:
        ctx["address"] = company.company_address
    if company.established_at:
        ctx["established_at"] = _format_date_cn(company.established_at)  # "2015年3月20日"
    if company.business_term_start or company.business_term_end:
        ctx["business_term"] = _format_business_term(
            company.business_term_start, company.business_term_end
        )  # "2015年3月20日至2045年3月19日" 或 "长期"
    if company.registered_capital_10k is not None:
        ctx["registered_capital"] = f"{company.registered_capital_10k}万元"
    if company.business_scope:
        ctx["business_scope"] = company.business_scope
    if company.bank_name:
        ctx["bank_name"] = company.bank_name
    if company.bank_account:
        ctx["bank_account"] = company.bank_account
    if company.registration_authority:
        ctx["registration_authority"] = company.registration_authority
    return ctx


def _staff_to_ctx(staff) -> dict[str, str]:
    """Staff（法定代表人）→ 上下文字段。"""
    ctx = {}
    if staff.name:
        ctx["staff_name"] = staff.name
    if staff.gender:
        ctx["gender"] = _choice_label(GENDER, staff.gender)  # "男"/"女"
    if staff.id_number and len(staff.id_number) == 18:
        ctx["age"] = str(_calc_age_from_id(staff.id_number))
        # 可选：拆分出生日期
        ctx["birth_date"] = _format_date_cn(_parse_birth_from_id(staff.id_number))
    if staff.position:
        ctx["position"] = staff.position
    if staff.phone:
        ctx["phone"] = staff.phone
    return ctx


# ── 格式化辅助 ──

def _format_date_cn(d: date) -> str:
    """date → '2015年3月20日'。"""
    return f"{d.year}年{d.month}月{d.day}日"


def _format_business_term(start: Optional[date], end: Optional[date]) -> str:
    """营业期限格式化。end 为空或遥远的未来 → '长期'。"""
    if not start:
        return ""
    if not end or end.year >= 2099:
        return f"{_format_date_cn(start)}至长期"
    return f"{_format_date_cn(start)}至{_format_date_cn(end)}"


def _calc_age_from_id(id_number: str) -> int:
    """从 18 位身份证号计算年龄。"""
    birth_year = int(id_number[6:10])
    today = date.today()
    return today.year - birth_year


def _parse_birth_from_id(id_number: str) -> date:
    """从身份证号解析出生日期。"""
    return date(int(id_number[6:10]), int(id_number[10:12]), int(id_number[12:14]))


def _choice_label(choices, value) -> str:
    """从 choices 列表找对应 label，找不到返回原值。"""
    for k, v in choices:
        if k == value:
            return v
    return value or ""
```

### 3.4 `label_mappings.py` — 标签映射表

```python
"""标签 → 上下文 key 映射表。

匹配规则：模板行中出现"标签关键词"即视为匹配，将该行空白处填充对应 ctx key 的值。
同义标签映射到同一 ctx key（如"投标人"/"投标单位"/"单位名称" → company_name）。
"""

from typing import Dict, List

# 标签关键词 → ctx_key
# 同一 ctx_key 可有多个同义标签（按出现频率排序，高频在前）
LABEL_TO_CTX: Dict[str, List[str]] = {
    "company_name": [
        "投标单位", "投标人", "单位名称", "公司名称", "企业名称",
        "我方", "本公司", "乙方",
    ],
    "uscc": [
        "统一社会信用代码", "信用代码", "统一信用代码",
    ],
    "legal_person": [
        "法定代表人", "法人",
    ],
    "enterprise_type": [
        "企业类型", "单位性质", "经济性质",
    ],
    "address": [
        "住所", "地址", "企业住所", "注册地址", "经营地址",
    ],
    "established_at": [
        "成立时间", "成立日期", "注册时间",
    ],
    "business_term": [
        "经营期限", "营业期限", "有效期",
    ],
    "registered_capital": [
        "注册资本", "注册资金",
    ],
    "business_scope": [
        "经营范围",
    ],
    "bank_name": [
        "开户行", "开户银行",
    ],
    "bank_account": [
        "账号", "银行账号", "开户账号",
    ],
    "registration_authority": [
        "登记机关",
    ],
    # ── 人员信息（Staff） ──
    "staff_name": [
        "姓名", "法人代表姓名",
    ],
    "gender": [
        "性别",
    ],
    "age": [
        "年龄", "年纪",
    ],
    "position": [
        "职务", "职位", "岗位",
    ],
    "phone": [
        "电话", "联系电话", "手机号码",
    ],
}

# 反向索引：标签关键词 → ctx_key（运行时自动生成，无需手填）
# 构建方式：{fwd for ctx_key, labels in LABEL_TO_CTX.items() for fwd in labels}
```

### 3.5 `slot_filler.py` 改造 — 新增 `fill_label_slots`

```python
# 在 slot_filler.py 顶部新增导入
from credit_library.services.fill_context import build_fill_context
from credit_library.services.label_mappings import LABEL_TO_CTX

# ── 新增：标签模式正则 ──
# 匹配行尾的"标签：______"或"标签："后跟空白/换行
# 支持：全角/半角冒号、中英文混用、标签后带空格
_LABEL_LINE_RE = re.compile(
    r"^([\s　]*)([一-龥A-Za-z0-9]+(?:[\s　]+[一-龥A-Za-z0-9]+)*)"
    r"[\s　]*[:：][\s　]*$"
)

# 构建反向索引（启动时一次）
_TAG_TO_CTX: dict[str, str] = {}
for _ctx_key, _labels in LABEL_TO_CTX.items():
    for _label in _labels:
        _TAG_TO_CTX[_label] = _ctx_key


def fill_label_slots(template: str, task) -> str:
    """基于标签的槽位填充。扫描模板中的"标签："模式，按映射表从上下文取值填充。

    填充规则：
    - 模板行匹配到已知标签 → 替换为该标签对应的值（冒号后空白处填入）。
    - 标签在映射表中但上下文无值 → 保留原标签行（留空，用户手动填）。
    - 标签不在映射表中 → 原样保留。
    - 非标签行（正文、法律措辞）→ 原样保留。

    示例：
        输入:  "投 标 人：\\n地 址："
        输出:  "投 标 人：北京XX科技有限公司\\n地 址：北京市海淀区XX路1号"
    """
    ctx = build_fill_context(task)
    if not ctx:
        return template

    lines = template.split("\n")
    filled = []
    for line in lines:
        m = _LABEL_LINE_RE.match(line)
        if not m:
            filled.append(line)
            continue
        prefix = m.group(1)      # 前导空白（缩进）
        label = m.group(2).strip()  # 标签文本
        # 查找映射（支持带空格的标签，如"投 标 人"）
        ctx_key = _match_label(label)
        if not ctx_key:
            filled.append(line)
            continue
        val = ctx.get(ctx_key, "")
        if val:
            # 保持原行格式，冒号后填入值
            filled.append(f"{prefix}{label}：{val}")
        else:
            # 上下文无值 → 保留原行（用户手动填）
            filled.append(line)
    return "\n".join(filled)


def _match_label(label: str) -> Optional[str]:
    """标签 → ctx_key 模糊匹配。

    策略：
    1. 精确匹配（去空格后）
    2. 子串匹配（标签关键词被包含在 label 中）
    """
    normalized = label.replace(" ", "").replace("　", "")
    # 精确匹配
    if normalized in _TAG_TO_CTX:
        return _TAG_TO_CTX[normalized]
    # 子串匹配（长词优先，避免"地址"匹配到"企业住所"之前）
    best_key, best_len = None, 0
    for tag, ctx_key in _TAG_TO_CTX.items():
        tag_norm = tag.replace(" ", "")
        if tag_norm in normalized and len(tag_norm) > best_len:
            best_key, best_len = ctx_key, len(tag_norm)
    return best_key
```

### 3.6 调用方改造

`backend/zhibiao/views/write_full_content.py:477-483`

```python
# 旧代码：
from credit_library.services.slot_filler import fill_simple_slots
template_content = fill_simple_slots(template_content, task_obj)

# 新代码：
from credit_library.services.slot_filler import fill_simple_slots, fill_label_slots
# 先跑标签模式（覆盖绝大多数投标文件格式）
template_content = fill_label_slots(template_content, task_obj)
# 再跑旧 {{}} 模式（兼容已手动插入占位符的模板）
template_content = fill_simple_slots(template_content, task_obj)
```

## 4. "法定代表人身份证明"模板逐字段验证

### 4.1 输入模板

```
投 标 人：
单位性质：
地 址：
成立时间： 年 月 日
经营期限：
姓 名： 性 别：
年 龄： 职 务：
系 （投标人名称）的法定代表人。
特此证明。
附：法定代表人身份证复印件。（须正反面复印）
投标人： （盖单位章）
        年 月 日
```

### 4.2 逐行分析

| 行 | 标签 | ctx_key | 数据源 | 能否自动填 | 备注 |
|---|---|---|---|---|---|
| `投 标 人：` | 投标人 | `company_name` | CompanyInfo | ✅ | |
| `单位性质：` | 单位性质 | `enterprise_type` | CompanyInfo | ✅ | choices → "有限责任公司"等 |
| `地 址：` | 地址 | `address` | CompanyInfo | ✅ | |
| `成立时间： 年 月 日` | 成立时间 | `established_at` | CompanyInfo | ✅ | 需处理" 年 月 日"占位符（见 §4.3） |
| `经营期限：` | 经营期限 | `business_term` | CompanyInfo | ✅ | |
| `姓 名：` | 姓名 | `staff_name` | Staff(法人) | ✅ | |
| `性 别：` | 性别 | `gender` | Staff(法人) | ✅ | choices → "男"/"女" |
| `年 龄：` | 年龄 | `age` | Staff(法人).id_number | ✅ | 从身份证号计算 |
| `职 务：` | 职务 | `position` | Staff(法人) | ✅ | |
| `系 （投标人名称）的法定代表人。` | — | — | — | 保留原文 | 正文行，不处理 |
| `特此证明。` | — | — | — | 保留原文 | 正文行 |
| `附：法定代表人身份证复印件...` | — | — | — | 保留原文 | 正文行 |
| `投标人： （盖单位章）` | 投标人 | `company_name` | CompanyInfo | ✅ | 行内标签，需特殊处理 |
| `年 月 日` | — | — | — | 保留原文 | 日期占位，非公司信息 |

### 4.3 特殊处理：行内占位符

部分模板把标签和值放在同一行，且有" 年 月 日"这类占位符：

```
成立时间： 年 月 日
```

策略：当标签行尾部有 `年 月 日` / `年` / `月` 等占位符时，用格式化后的完整日期**替换**占位符部分：

```python
# 在 fill_label_slots 中增加
_PLACEHOLDER_RE = re.compile(r"\s*[年月日\s]+(?:至[年月日\s]*)?$")
```

或者更简单的做法：如果该行已有部分占位符文本（如" 年 月 日"），用值**整行替换**冒号后的内容。

### 4.4 预期输出

```
投 标 人：北京XX科技有限公司
单位性质：有限责任公司
地 址：北京市海淀区XX路1号
成立时间：2015年3月20日
经营期限：2015年3月20日至长期
姓 名：张三  性 别：男
年 龄：45  职 务：总经理
系 （投标人名称）的法定代表人。
特此证明。
附：法定代表人身份证复印件。（须正反面复印）
投标人：北京XX科技有限公司 （盖单位章）
        年 月 日
```

## 5. 边界与限制

### 5.1 已知限制

| 场景 | 行为 | 理由 |
|---|---|---|
| 模板中无标签（纯法律文本） | 原样返回 | 无需填充 |
| 标签在映射表中但 CompanyInfo/Staff 无数据 | 保留标签行留空 | 不编造数据 |
| 标签不在映射表中 | 原样保留 | 用户可能故意留白 |
| Staff 表中无法人（bidder_identity=3） | 人员字段全部留空 | 需用户先在人员管理中录入 |
| 身份证号格式异常 | 年龄留空，不报错 | graceful degradation |

### 5.2 不做的事

- **不做 LLM 识别**：标签映射是确定性的，不依赖 LLM 猜字段。
- **不做跨人员选择**：法定代表人唯一（bidder_identity=3，每个资信库一个），不需要用户选。
- **不修改 CompanyInfo/Staff 模型**：现有字段够用，无需加字段。

## 6. 测试计划

### 6.1 单元测试

`backend/credit_library/tests/test_label_fill.py`

```python
class LabelFillTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.library = CreditLibrary.objects.create(name="测试资信库")
        cls.company = CompanyInfo.objects.create(
            library=cls.library,
            company_name="北京XX科技有限公司",
            unified_social_credit_code="91110108MA00XXXX0X",
            legal_person="张三",
            enterprise_type="2",  # 有限责任公司
            company_address="北京市海淀区XX路1号",
            established_at=date(2015, 3, 20),
            business_term_start=date(2015, 3, 20),
            business_term_end=None,  # 长期
            registered_capital_10k=Decimal("5000.00"),
        )
        cls.staff = Staff.objects.create(
            library=cls.library,
            name="张三",
            id_number="110108197901011234",  # → 男, 46岁
            gender="1",
            position="总经理",
            bidder_identity="3",
        )
        cls.task = TaskBid.objects.create(
            bid_name="测试", creator_id=1, dept_belong_id=1,
            company_id=cls.library.id,
        )

    def test_fill_full_template(self):
        template = "投 标 人：\n单位性质：\n地 址：\n成立时间： 年 月 日\n经营期限：\n姓 名： 性 别：\n年 龄： 职 务："
        out = fill_label_slots(template, self.task)
        self.assertIn("北京XX科技有限公司", out)
        self.assertIn("有限责任公司", out)
        self.assertIn("2015年3月20日", out)
        self.assertIn("张三", out)
        self.assertIn("男", out)
        self.assertIn("总经理", out)

    def test_missing_staff_leaves_blank(self):
        Staff.objects.all().delete()
        template = "姓 名："
        out = fill_label_slots(template, self.task)
        # 无法人 → 姓名行保留
        self.assertIn("姓 名：", out)

    def test_unknown_label_preserved(self):
        template = "不存在的标签：\n正文内容"
        out = fill_label_slots(template, self.task)
        self.assertIn("不存在的标签：", out)
        self.assertIn("正文内容", out)
```

### 6.2 回归测试

- 现有 `test_slot_filler.py` 全部用例仍通过（旧 `fill_simple_slots` 不改）。
- 现有 `test_snapshot_binding.py` 全部用例仍通过。
- 现有 `test_business_template_html.py` 全部用例仍通过。

### 6.3 集成测试（手动）

在商务标编写流程中验证：

1. 创建资信库 → 录入 CompanyInfo（含成立时间、经营期限）。
2. 在人员管理中录入一名 `bidder_identity=3`（法人）的 Staff（含身份证号、性别、职位）。
3. 创建标书任务 → 绑定该资信库。
4. 在目录中拖入"法定代表人身份证明"模板（或手动创建，内容带标签）。
5. 触发商务标编写 → 检查 `template_content` 是否已正确填充。

## 7. 文件变更清单

| 文件 | 操作 | 说明 |
|---|---|---|
| `backend/credit_library/services/fill_context.py` | **新增** | 构建统一填充上下文 |
| `backend/credit_library/services/label_mappings.py` | **新增** | 标签→ctx_key 映射表 |
| `backend/credit_library/services/slot_filler.py` | **修改** | 新增 `fill_label_slots` + `_match_label` |
| `backend/zhibiao/views/write_full_content.py` | **修改** | 调用方增加 `fill_label_slots` |
| `backend/credit_library/tests/test_label_fill.py` | **新增** | 标签填充单元测试 |

## 8. 后续可扩展（不在本次范围）

- **授权代表（bidder_identity=2）**：当模板是"授权委托书"时，查 `bidder_identity=2` 的 Staff。可通过模板 `node_type` 或标题关键词区分。
- **多人员模板**：如"项目班子一览表"需要列出多个 Staff → 走 material 槽位推荐，不在 simple 填充范围。
- **业绩/证书动态列表**：已有 `recommend_material_slots`，不在本次范围。
- **日期字段智能识别**：模板中"年 月 日"自动替换为当前日期（用于落款日期）。