from abc import ABC, abstractmethod


class CollectorResult:
    def __init__(self, jobs=None, warnings=None, errors=None):
        self.jobs = jobs or []
        self.warnings = warnings or []
        self.errors = errors or []


class BaseCollector(ABC):
    @abstractmethod
    def collect(self, cities, date_filter=None, max_pages=10, on_job=None, should_continue=None):
        raise NotImplementedError
