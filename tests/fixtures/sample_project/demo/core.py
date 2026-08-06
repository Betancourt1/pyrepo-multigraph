import math as m

from .helpers import helper


class Base:
    pass


def decorator(target):
    return target


@decorator
class Engine(Base):
    def __init__(self, value):
        self.value = value

    def run(self, values):
        for value in values:
            helper(value)
        try:
            return helper(self.value)
        except ValueError as error:
            raise RuntimeError(error)
