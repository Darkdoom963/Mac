from enum import Enum


class Role(str, Enum):
    ORDER_SOURCE = "order_source"
    DISPATCHER = "dispatcher"
    ROBOT = "robot"
    CHARGER_MANAGER = "charger_manager"
    MONITOR = "monitor"


class Permission(str, Enum):
    PUBLISH_TASK = "publish_task"
    ASSIGN_TASK = "assign_task"
    EXECUTE_TASK = "execute_task"
    BID_FOR_TASK = "bid_for_task"
    DELEGATE_TASK = "delegate_task"
    REQUEST_RESOURCE = "request_resource"
    ALLOCATE_RESOURCE = "allocate_resource"
    USE_ROUTE_PLANNER = "use_route_planner"
    READ_AUDIT = "read_audit"
    RAISE_ALARM = "raise_alarm"


class Performative(str, Enum):
    """Коммуникативные акты (по мотивам FIPA-ACL)."""
    REQUEST = "request"
    INFORM = "inform"
    CFP = "cfp"
    PROPOSE = "propose"
    REFUSE = "refuse"
    ACCEPT_PROPOSAL = "accept-proposal"
    REJECT_PROPOSAL = "reject-proposal"
    CONFIRM = "confirm"
    FAILURE = "failure"
    CANCEL = "cancel"


class Topic:
    """Темы сообщений. Канал в спецификации разрешает конкретные темы."""
    TASK_NEW = "task.new"
    TASK_ASSIGN = "task.assign"
    TASK_CFP = "task.cfp"
    TASK_BID = "task.bid"
    TASK_AWARD = "task.award"
    TASK_REJECT = "task.reject"
    TASK_DECLINE = "task.decline"
    TASK_DELEGATE = "task.delegate"
    TASK_DONE = "task.done"
    TASK_FAIL = "task.fail"
    TASK_RECEIVED = "task.received"
    TASK_CANCEL = "task.cancel"
    ROBOT_STATE = "robot.state"
    CHARGE_REQUEST = "charge.request"
    CHARGE_GRANT = "charge.grant"
    CHARGE_RELEASE = "charge.release"
    CHARGE_REVOKE = "charge.revoke"
    CHARGE_ARRIVED = "charge.arrived"
    CHARGE_WAIT = "charge.wait"
    CHARGE_PREEMPT = "charge.preempt"
    CHARGE_SANCTION = "charge.sanction"
    AUDIT_EVENT = "audit.event"
    ALARM = "monitor.alarm"