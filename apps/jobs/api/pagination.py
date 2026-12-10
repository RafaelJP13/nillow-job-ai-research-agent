from rest_framework.pagination import LimitOffsetPagination


class JobPagination(LimitOffsetPagination):
    default_limit = 100
    max_limit = 500
