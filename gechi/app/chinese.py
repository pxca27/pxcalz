from functools import lru_cache

from opencc import OpenCC

_simplifier = OpenCC("t2s")


@lru_cache(maxsize=4096)
def simplified(text):
    return _simplifier.convert(text)
