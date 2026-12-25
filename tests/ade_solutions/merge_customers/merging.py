from directory import Directory
from models import Customer


class MergeError(Exception):
    """These two cannot be merged. The message is shown to support."""


def merge(directory: Directory, keep_id: str, other_id: str) -> Customer:
    keep, other = directory.get(keep_id), directory.get(other_id)
    if keep.id == other.id:
        raise MergeError("This is the same customer already.")
    for order in directory.orders_of(other.id):
        order.customer_id = keep.id
    keep.full_name = keep.full_name or other.full_name
    keep.phone_number = keep.phone_number or other.phone_number
    keep.loyalty_points += other.loyalty_points
    keep.wants_mail = keep.wants_mail and other.wants_mail
    del directory.customers[other.id]
    directory.moved[other.id] = keep.id
    return keep
