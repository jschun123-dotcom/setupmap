"""운영자가 누른 다시 학습과 배포를 GitLab 에 전한다 (이슈 #582, 결정 151). 열쇠는 이 프로세스에만 있다."""
import logging

from ..db import read, tx
from ..integrations import gitlab_trigger
from ..modules.m18_training import retrain

IDLE_SECONDS = 5

log = logging.getLogger(__name__)


def run_once() -> bool:
    ready = gitlab_trigger.ready()
    with read() as db:
        todo = retrain.has_work(db, ready)
    if not todo:
        return False
    with tx() as db:
        retrain.tell_key(db, ready)
        retrain.give_up(db)
        turn = retrain.claim(db)  # 부르기 전에 '불렀음'으로 적는다. 여기서 죽어도 같은 것을 두 번 부르지 않는다
    if turn is None:
        return False
    try:
        number, url = gitlab_trigger.start(turn["variables"])
    except gitlab_trigger.TriggerError as e:
        log.warning("%d번 학습의 %s 부르기 실패: %s", turn["run_no"], turn["what"], e)
        with tx() as db:
            retrain.not_called(db, turn, str(e))
    else:
        log.info("%d번 학습의 %s: 파이프라인 %d", turn["run_no"], turn["what"], number)
        with tx() as db:
            retrain.called(db, turn, number, url)
    return True
