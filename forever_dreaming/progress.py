"""Progress helpers for long-running scraper tasks."""

try:
    from tqdm import tqdm
except ImportError:  # pragma: no cover
    class tqdm:  # type: ignore[override]
        def __init__(self, iterable=None, total=None, desc=None, leave=True):
            self.iterable = iterable
            self.total = total
            self.desc = desc or "progress"
            self.leave = leave
            self.count = 0
            if self.total is not None:
                print(f"{self.desc}: 0/{self.total}")

        def __iter__(self):
            if self.iterable is None:
                return iter(())
            for item in self.iterable:
                self.count += 1
                if self.total is not None:
                    print(f"{self.desc}: {self.count}/{self.total}")
                yield item

        def update(self, n=1):
            self.count += n
            if self.total is not None:
                print(f"{self.desc}: {self.count}/{self.total}")

        def set_postfix_str(self, text):
            print(f"{self.desc}: {text}")

        def close(self):
            return None
