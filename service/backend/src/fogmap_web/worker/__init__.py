"""뒤쪽 작업 프로그램. 실행: python -m fogmap_web.worker

STOP 은 SIGTERM 을 받으면 켜진다. 오래 걸리는 루프는 단계 사이에 STOP.is_set() 을 보고 멈춘다.
"""
import threading

STOP = threading.Event()
