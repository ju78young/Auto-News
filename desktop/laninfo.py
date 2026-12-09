"""사내망(LAN) 접속 주소 자동 감지.

인터넷이 되는 PC 1대가 중계 서버가 되고, 나머지 사내 PC·태블릿·폰은
이 주소로 접속한다. 시작 배너와 설정 화면에 이 주소를 크게 보여 준다.
"""
from __future__ import annotations

import socket


def _is_private(ip: str) -> bool:
    parts = ip.split(".")
    if len(parts) != 4 or not all(p.isdigit() for p in parts):
        return False
    a, b = int(parts[0]), int(parts[1])
    return (
        a == 10
        or (a == 172 and 16 <= b <= 31)
        or (a == 192 and b == 168)
        or (a == 169 and b == 254)
    )


def local_ipv4_addresses() -> list[str]:
    """이 PC가 가진 사설 IPv4 주소 목록(우선순위: 기본 게이트웨이로 나가는 주소 먼저)."""
    found: list[str] = []
    # 1) 기본 경로로 나가는 주소 — 실제로 사내망에서 쓰는 주소일 확률이 가장 높다.
    for probe in ("8.8.8.8", "10.255.255.255", "192.168.255.255"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.connect((probe, 80))
                ip = s.getsockname()[0]
            finally:
                s.close()
            if ip and ip not in found and not ip.startswith("127."):
                found.append(ip)
            if found:
                break
        except OSError:
            continue
    # 2) 호스트 이름 해석으로 나머지 주소 보강(유선/무선/가상 어댑터)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip and ip not in found and not ip.startswith("127."):
                found.append(ip)
    except OSError:
        pass
    private = [ip for ip in found if _is_private(ip)]
    return private or found


def primary_lan_ip() -> str | None:
    ips = local_ipv4_addresses()
    return ips[0] if ips else None


def access_urls(port: int) -> dict:
    """설정 화면/배너용 접속 주소 묶음."""
    ips = local_ipv4_addresses()
    urls = [f"http://{ip}:{port}" for ip in ips]
    return {
        "port": port,
        "local_url": f"http://127.0.0.1:{port}",
        "lan_urls": urls,
        "primary_lan_url": urls[0] if urls else None,
        "hostname": socket.gethostname(),
    }
