#from .base import AllocationMechanism
#from .centralized import CentralizedAllocation
#from .contract_net import ContractNet

# Чтобы добавить механизм (ЛР2): создайте класс и зарегистрируйте его здесь.
#ALLOCATION_MECHANISMS = {
#    CentralizedAllocation.name: CentralizedAllocation,
#    ContractNet.name: ContractNet,
#}


#def create_allocation(name: str) -> AllocationMechanism:
#    try:
#        return ALLOCATION_MECHANISMS[name]()
#    except KeyError:
#        raise ValueError(
#            f"Неизвестный механизм '{name}'. Доступны: {list(ALLOCATION_MECHANISMS)}")
from .base import AllocationMechanism
from .centralized import CentralizedAllocation
from .contract_net import ContractNet
from .auction import SealedBidAuction

ALLOCATION_MECHANISMS = {
    cls.name: cls
    for cls in (CentralizedAllocation, ContractNet, SealedBidAuction)
}


def create_allocation(name: str) -> AllocationMechanism:
    try:
        return ALLOCATION_MECHANISMS[name]()
    except KeyError:
        raise ValueError(
            f"Неизвестный механизм: {name}. Доступны: {list(ALLOCATION_MECHANISMS)}")