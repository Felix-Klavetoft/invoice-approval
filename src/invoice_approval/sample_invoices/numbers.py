from hashlib import sha256
lazy from collections.abc import Sequence


class SeededNumbers:
    def __init__(self, seed: int) -> None:
        self._seed = seed
        self._drawn = 0

    def below(self, limit: int) -> int:
        digest = sha256(f"{self._seed}:{self._drawn}".encode()).digest()
        self._drawn += 1
        return int.from_bytes(digest) % limit

    def between(self, lowest: int, highest: int) -> int:
        return lowest + self.below(highest - lowest + 1)

    def pick[T](self, options: Sequence[T]) -> T:
        return options[self.below(len(options))]

    def pick_different[T](self, options: Sequence[T], count: int) -> tuple[T, ...]:
        left = list(options)
        return tuple(left.pop(self.below(len(left))) for _ in range(count))
