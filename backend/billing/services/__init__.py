"""计费服务层。"""


class BillingError(Exception):
    """计费业务异常。"""

    def __init__(self, message, code="BILLING_ERROR", status_code=400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class QuotaInsufficientError(BillingError):
    """额度不足：返回 402，前端据此打开购买弹窗。"""

    def __init__(self, message="剩余生成次数不足，请先购买套餐"):
        super().__init__(message, code="INSUFFICIENT_QUOTA", status_code=402)


class TaskPermissionError(BillingError):
    """任务不属于当前用户或缺少归属。"""

    def __init__(self, message="无权操作该标书任务", code="TASK_FORBIDDEN", status_code=403):
        super().__init__(message, code=code, status_code=403)
