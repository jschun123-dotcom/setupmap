"""찾은 것의 종류를 보고 맞는 자리를 정한다 (12-22 달 충돌구 조사에서 충돌구 저장소가 '라이선스·비용·보안'과 '스킬·MCP'에 들어감).

어느 자리를 찾다 나왔든, 그 자리의 말이 이름과 한 줄에 없으면 저장소는 라이브러리나 비슷한 서비스로 옮긴다. 버리지는 않는다.
"""
import re

from ..integrations.sources import Found, github, huggingface
from ..modules.m03_scope import slots
from . import wording

DATA, LIBRARY, MODEL, SKILL, INFRA, SERVICE, LICENSE, ARCHITECTURE, STANDARDS = 4, 5, 6, 7, 8, 10, 11, 13, 15
KEEPS = {n: frozenset(words.split()) for n, words in {
    DATA: "data dataset datasets database catalog catalogue catalogues catalogs archive archives corpus csv images imagery",
    MODEL: "model models pretrained weights checkpoint checkpoints",
    SKILL: "mcp skill skills agent agents plugin plugins claude codex cursor copilot",
    INFRA: """deploy deployment docker compose kubernetes helm terraform ansible infrastructure cloud server servers serverless hosting
              pipeline pipelines workflow workflows queue broker database storage monitoring gateway cluster""",
    LICENSE: """license licenses licence licences licensing copyright legal law laws policy policies terms compliance regulation regulations
                gdpr privacy security vulnerability vulnerabilities cve audit cost costs pricing price billing spdx sbom""",
    ARCHITECTURE: """architecture architectures architectural blueprint blueprints microservice microservices monolith backend diagram diagrams
                     schema schemas erd openapi swagger asyncapi graphql grpc protobuf rest api apis event events""",
    STANDARDS: """standard standards specification specifications spec specs format formats schema schemas protocol protocols convention
                  conventions guideline guidelines validator iso rfc w3c ogc interoperability""",
    slots.PLATFORM: """linux windows macos ubuntu debian android ios arm x86 amd cpu gpu cuda raspberry jetson arduino embedded firmware
                       runtime platform platforms wsl os""",
    slots.OUTSIDE: "api apis webhook webhooks oauth integration integrations connector connectors saas service services endpoint endpoints client",
    slots.SETTINGS: "config configs configuration configurations env dotenv environment settings setting secret secrets vault variables credentials",
    slots.KEPT_AT: """log logs logging logger logrotate cache caches temp temporary tmp directory directories folder folders appdata xdg paths
                      storage volume volumes backup""",
    slots.HOSTS: """plugin plugins extension extensions addon addons integration integrations client clients host hosts editor browser ide
                    compatible compatibility""",
    slots.JOINING: """install installation installer setup manifest config configuration plugin plugins extension extensions addon addons marketplace
                      registry register entrypoint mcp""",
    slots.TALKING: """protocol protocols transport transports stdio http sse websocket websockets rpc jsonrpc grpc ipc socket sockets stream streams
                      streaming message messages messaging""",
    slots.COMMANDS: """cli command commands subcommand subcommands option options flag flags argument arguments argparse terminal shell completion
                       completions""",
}.items()}
KOREAN = {LICENSE: ("라이선스", "저작권", "약관", "정책", "법", "규칙", "규정", "개인정보", "보안", "취약점", "비용", "요금", "가격")}
# 라이선스 자리에서 일반 웹에 물을 때 있어야 하는 말. 'license plate'(번호판)의 license 는 뜻이 다르다
TERMS_WORDS = KEEPS[LICENSE] - {"audit", "security", "cost", "costs", "price", "pricing", "billing", "compliance"}
_PLATE = re.compile(r"(licen[sc]e|number)\s+plates?|driver'?s?\s+licen[sc]e", re.I)
LIBRARY_WORDS = frozenset("library libraries package packages toolkit toolbox module sdk api wrapper bindings".split())


def terms_query(query: str, purpose: list[str]) -> list[str]:
    """라이선스 자리에서 일반 웹에 물을 낱말. 목적의 낱말과 라이선스의 낱말이 함께 있을 때만이고, 아니면 빈 목록(묻지 않음)."""
    words = list(dict.fromkeys(wording.WORD.findall(query)))
    mine = [w for w in words if wording.stem(w) in purpose][:wording.MOST - 1]
    terms = [w for w in words if w.lower() in TERMS_WORDS and w not in mine][:1]
    return mine + terms if mine and terms else []


def about_terms(found: Found, purpose: list[str]) -> bool:
    """일반 웹에서 찾은 것이 이 목적의 라이선스나 정책 이야기인가."""
    words = {w for w in re.findall(r"[a-z]+", _PLATE.sub(" ", found.name).lower())}
    return bool(words & TERMS_WORDS and {wording.stem(w) for w in words} & set(purpose))


def slot_for(slot: int, found: Found, wanted: set[int]) -> int:
    """wanted: 이번 범위안에서 보기로 한 자리. 옮길 자리가 거기 없으면 그대로 둔다."""
    if m := huggingface.PAGE.fullmatch(found.url):
        home = DATA if m[1] else MODEL
        return home if home in wanted else slot
    repo = github.PAGE.fullmatch(found.url)
    if slot not in KEEPS or not (repo or slot == LICENSE):
        return slot
    said = f"{found.name} {found.line}".lower()
    words = set(re.findall(r"[a-z]+", said))
    if words & KEEPS[slot] or any(w in said for w in KOREAN.get(slot, ())):
        return slot
    home = (LIBRARY, SERVICE) if repo and words & LIBRARY_WORDS else (SERVICE, LIBRARY) if repo else (SERVICE,)
    return next((n for n in home if n in wanted), slot)
