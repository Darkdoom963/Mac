from ..core.types import Permission as P, Role as R, Topic as T
from .model import (ChannelSpec, ExtensionPoint, MASSpec, RelationSpec,
                    ResourceSpec, RoleSpec, RuleSpec, ToolSpec)

# ----------------------------------------------------------------------------
# Роли: цели, знания, состояния, действия, полномочия, средства
# ----------------------------------------------------------------------------
ROLES = (
    RoleSpec(
        role=R.ORDER_SOURCE,
        title="Заказчик (источник заявок)",
        description="Формирует заявки на перемещение грузов и получает уведомления об их выполнении.",
        cardinality="1",
        goals=("Все заявки выполнены в срок",),
        knowledge=("Собственные заявки и их статусы", "Адрес диспетчера"),
        states=("generating", "finished"),
        actions=("создать заявку", "отправить заявку диспетчеру",
                 "принять уведомление о выполнении"),
        permissions=frozenset({P.PUBLISH_TASK}),
    ),
    RoleSpec(
        role=R.DISPATCHER,
        title="Диспетчер (координатор)",
        description="Единая точка входа заявок. Исполняет выбранный механизм распределения задач.",
        cardinality="1",
        goals=("Минимизировать время выполнения и число просрочек",
               "Минимизировать затраты на координацию (число сообщений)"),
        knowledge=("Реестр заявок и их статусов",
                   "Устаревшие оценки состояния роботов (по heartbeat)",
                   "Список роботов, подозреваемых в отказе"),
        states=("active (ведёт открытые торги, очередь отложенных заявок, "
                "восстановление после отказов)",),
        actions=("принять заявку", "выбрать исполнителя", "назначить задачу",
                 "объявить торги (CFP)", "присудить задачу",
                 "переназначить задачу после отказа робота или его отказа от задачи",
                 "обнаружить отказ по heartbeat", "уведомить заказчика",
                 "отправить аудит-событие"),
        permissions=frozenset({P.ASSIGN_TASK, P.USE_ROUTE_PLANNER}),
        tools=("route_planner",),
    ),
    RoleSpec(
        role=R.ROBOT,
        title="Робот-курьер (исполнитель)",
        description="Автономный исполнитель: перевозит грузы, управляет своим зарядом и очередью.",
        cardinality="N (3..50)",
        goals=("Выполнять принятые заявки до дедлайна",
               "Не допускать полной разрядки",
               "Обеспечить себе доступ к зарядке"),
        knowledge=("Собственные позиция, заряд, очередь, скорость, грузоподъёмность",
                   "Координаты зарядных станций (после выдачи слота)",
                   "Оценки стоимости задач"),
        states=("idle", "to_pickup", "to_dropoff", "wait_charge",
                "to_charger", "charging", "broken"),
        actions=("двигаться", "забрать и сдать груз", "оценить стоимость задачи",
                 "подать ставку или отказаться", "принять или отклонить назначение",
                 "запросить и освободить слот зарядки", "отправить heartbeat",
                 "делегировать задачу пиру (ЛР2)"),
        permissions=frozenset({P.EXECUTE_TASK, P.BID_FOR_TASK, P.DELEGATE_TASK,
                               P.REQUEST_RESOURCE, P.USE_ROUTE_PLANNER}),
        tools=("route_planner",),
    ),
    RoleSpec(
        role=R.CHARGER_MANAGER,
        title="Менеджер зарядных станций",
        description="Владелец ограниченного ресурса (слоты зарядки). Разрешает конфликты за слоты.",
        cardinality="1",
        goals=("Не превышать вместимость станций",
               "Использовать слоты эффективно и справедливо"),
        knowledge=("Станции и их занятость", "Очередь запросов", "Сроки аренды слотов"),
        states=("active",),
        actions=("поставить запрос в очередь",
                 "выбрать победителей политикой ConflictPolicy",
                 "выдать слот (аренда с таймаутом)",
                 "отозвать слот по истечении аренды", "отправить аудит-событие"),
        permissions=frozenset({P.ALLOCATE_RESOURCE}),
    ),
    RoleSpec(
        role=R.MONITOR,
        title="Монитор (аудитор)",
        description="Наблюдает за аудит-событиями и фиксирует нарушения общесистемных ограничений.",
        cardinality="1",
        goals=("Выявлять нарушения ограничений (дедлайны, вместимость станций)",),
        knowledge=("Поток аудит-событий",),
        states=("observing",),
        actions=("принять событие", "проверить ограничения", "зафиксировать нарушение"),
        permissions=frozenset({P.READ_AUDIT, P.RAISE_ALARM}),
    ),
)

# ----------------------------------------------------------------------------
# Каналы связи: (роль-источник, роль-получатель, разрешённые темы)
# ----------------------------------------------------------------------------
CHANNELS = (
    ChannelSpec("orders", R.ORDER_SOURCE, R.DISPATCHER, (T.TASK_NEW,),
                "Публикация заявок"),
    ChannelSpec("notifications", R.DISPATCHER, R.ORDER_SOURCE, (T.TASK_DONE, T.TASK_FAIL, T.TASK_RECEIVED),
                "Уведомления заказчику"),
    ChannelSpec("commands", R.DISPATCHER, R.ROBOT,
                (T.TASK_ASSIGN, T.TASK_CFP, T.TASK_AWARD, T.TASK_REJECT, T.TASK_CANCEL),
                "Назначения, торги и отмена задач"),
    ChannelSpec("reports", R.ROBOT, R.DISPATCHER,
                (T.ROBOT_STATE, T.TASK_BID, T.TASK_DECLINE, T.TASK_DONE, T.TASK_FAIL),
                "Heartbeat, ставки, отказы, результаты"),
    ChannelSpec("peer", R.ROBOT, R.ROBOT,
                (T.TASK_DELEGATE, T.TASK_CFP, T.TASK_BID, T.TASK_AWARD,
                 T.TASK_REJECT, T.TASK_DECLINE),
                "Прямое взаимодействие роботов (аукцион, делегирование; ЛР2)",
                implemented=False),
    ChannelSpec("charge_req", R.ROBOT, R.CHARGER_MANAGER,
                (T.CHARGE_REQUEST, T.CHARGE_RELEASE),
                "Запрос и освобождение слота"),
    ChannelSpec("charge_resp", R.CHARGER_MANAGER, R.ROBOT,
                (T.CHARGE_GRANT, T.CHARGE_REVOKE),
                "Выдача и отзыв слота"),
    ChannelSpec("audit_dispatcher", R.DISPATCHER, R.MONITOR, (T.AUDIT_EVENT,),
                "Аудит диспетчера"),
    ChannelSpec("audit_charger", R.CHARGER_MANAGER, R.MONITOR, (T.AUDIT_EVENT,),
                "Аудит менеджера зарядки"),
    ChannelSpec("alarms", R.MONITOR, R.DISPATCHER, (T.ALARM,),
                "Тревоги монитора (ЛР4)", implemented=False),
)

# ----------------------------------------------------------------------------
# Связи для диаграммы ролей
# ----------------------------------------------------------------------------
RELATIONS = (
    RelationSpec(R.ORDER_SOURCE, R.DISPATCHER, "публикует заявки"),
    RelationSpec(R.DISPATCHER, R.ORDER_SOURCE, "уведомляет о выполнении"),
    RelationSpec(R.DISPATCHER, R.ROBOT, "назначает / объявляет торги"),
    RelationSpec(R.ROBOT, R.DISPATCHER, "heartbeat, ставки, отчёты"),
    RelationSpec(R.ROBOT, R.ROBOT, "делегирование / торги (ЛР2)"),
    RelationSpec(R.ROBOT, R.CHARGER_MANAGER, "запрашивает слот зарядки"),
    RelationSpec(R.CHARGER_MANAGER, R.ROBOT, "выдаёт / отзывает слот"),
    RelationSpec(R.DISPATCHER, R.MONITOR, "аудит-события"),
    RelationSpec(R.CHARGER_MANAGER, R.MONITOR, "аудит-события"),
    RelationSpec(R.MONITOR, R.DISPATCHER, "тревоги (ЛР4)"),
)

# ----------------------------------------------------------------------------
# Средства, ресурсы, правила, точки расширения
# ----------------------------------------------------------------------------
TOOLS = (
    ToolSpec("route_planner", "Внешний сервис оценки времени в пути",
             (R.DISPATCHER, R.ROBOT),
             ("недоступность (деградация до оценки по прямой)", "искажённые оценки")),
    ToolSpec("directory", "Каталог агентов по ролям (жёлтые страницы)",
             (R.DISPATCHER, R.ROBOT), ("устаревшие записи",)),
    ToolSpec("tracer", "Журнал трасс выполнения (JSONL)", (), ()),
)

RESOURCES = (
    ResourceSpec("charging_slots", "Слоты зарядных станций (вместимость ограничена)",
                 (R.ROBOT,),
                 "Конкуренция роботов за слоты; политика выбора задаётся ConflictPolicy"),
    ResourceSpec("tasks", "Заявки как объект конкуренции исполнителей", (R.ROBOT,),
                 "Конкурирующие ставки при торгах; результат определяет механизм распределения"),
)

RULES = (
    RuleSpec("R1", "Агенты взаимодействуют только через шину по разрешённым каналам "
                   "(роль-источник, роль-получатель, тема); прямой доступ к состоянию "
                   "другого агента запрещён."),
    RuleSpec("R2", "Назначать задачи может только роль с полномочием ASSIGN_TASK (диспетчер). "
                   "Робот вправе принять или отклонить назначение; передача другому роботу "
                   "возможна только при наличии DELEGATE_TASK."),
    RuleSpec("R3", "Робот принимает задачу, только если её вес не больше грузоподъёмности "
                   "и очередь короче max_queue."),
    RuleSpec("R4", "Задача в любой момент закреплена не более чем за одним исполнителем "
                   "(если инвариант нарушен, это фиксируется как дублирование выполнения)."),
    RuleSpec("R5", "Зарядный слот можно использовать только после grant. Вместимость станции "
                   "не превышается; аренда ограничена по времени (lease) и отзывается "
                   "по истечении."),
    RuleSpec("R6", "Робот шлёт heartbeat раз в H тиков. Отсутствие heartbeat дольше H*k тиков "
                   "означает подозрение на отказ, задачи робота переназначаются."),
    RuleSpec("R7", "Способ распределения задач и политика разрешения конфликтов задаются "
                   "конфигурацией и не меняют ни роли, ни каналы."),
    RuleSpec("R8", "Все сообщения и ключевые события пишутся в трассу."),
    RuleSpec("R9", "Время дискретно, задержка доставки не меньше 1 тика, порядок обработки "
                   "агентов фиксирован; при заданном seed эксперимент воспроизводим."),
)

EXTENSION_POINTS = (
    ExtensionPoint("ЛР2", "AllocationMechanism", "mas/mechanisms/allocation/",
                   "Новый механизм = новый класс + регистрация в ALLOCATION_MECHANISMS "
                   "(аукцион, распределённое делегирование через канал peer)"),
    ExtensionPoint("ЛР3", "ConflictPolicy", "mas/mechanisms/negotiation/",
                   "Политики выдачи слотов (приоритеты, штрафы, репутация); "
                   "ограничения монитора находятся в mas/agents/monitor.py"),
    ExtensionPoint("ЛР4", "FaultInjector + bus.interceptors", "mas/faults/",
                   "Диверсии: отказ робота, недоступность инструмента, подмена и потеря "
                   "сообщений; защита через полномочия, проверки в агентах, лимиты"),
)

WAREHOUSE_SPEC = MASSpec(
    name="Склад-МАС: автономные роботы-курьеры",
    description=("Многоагентная система распределения заявок на внутрискладские перевозки "
                 "между разнородными роботами с ограниченным ресурсом зарядки."),
    roles=ROLES,
    channels=CHANNELS,
    relations=RELATIONS,
    tools=TOOLS,
    resources=RESOURCES,
    rules=RULES,
    extension_points=EXTENSION_POINTS,
)

# Спецификация проверяется при импорте: некорректные данные сразу дадут ошибку.
assert not WAREHOUSE_SPEC.validate(), WAREHOUSE_SPEC.validate()