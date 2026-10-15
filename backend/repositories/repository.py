"""기존 관리 스크립트용 import. SQL은 기능별 repositories에 있습니다."""

from backend.common.repositories import Repository

__all__ = ["Repository"]
