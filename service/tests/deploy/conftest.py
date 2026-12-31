"""배포 시험 공통."""
import pytest

# 공개본에 없는 것(평가 자료, 앞 버전의 커밋)을 읽는 시험. 기대값은 고치지 않고 건너뛴다
NEEDS_PRIVATE = {
    "test_install_build.py::test_what_the_ai_gets_is_byte_for_byte_the_version_we_measured",
}


def pytest_collection_modifyitems(items):
    skip = pytest.mark.skip(reason="공개본에 없는 평가 자료나 앞 버전의 커밋을 읽는 시험")
    for item in items:
        if f"{item.path.name}::{item.name}".split("[")[0] in NEEDS_PRIVATE:
            item.add_marker(skip)
