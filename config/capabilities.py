"""
Appium Desired Capabilities 설정
SauceLabs My Demo App (네이티브 Android) 기준 — Android / iOS 공통

환경변수 (.env 파일에서 설정):
  - APPIUM_HOST: Appium 서버 호스트 (기본: 127.0.0.1)
  - APPIUM_PORT: Appium 서버 포트 (기본: 4723)
  - ANDROID_UDID: 실물 디바이스 시리얼 (선택, adb devices로 확인)
  - ANDROID_DEVICE_NAME: 디바이스 이름 (선택, Allure 리포트 표시용)
  - ANDROID_PLATFORM_VERSION: Android OS 버전 (선택)
  - IOS_DEVICE_NAME: iOS 시뮬레이터 이름 (기본: iPhone 17)
  - IOS_PLATFORM_VERSION: iOS 버전 (기본: 자동 — IOS_DEVICE_NAME 시뮬이 있는 설치 런타임 중 최신)
  - IOS_UDID: iOS 시뮬레이터 UUID (선택, 다중 시뮬 부팅 시 특정 시뮬 지정)
  - IOS_HEADLESS: 시뮬레이터 화면 창 없이 실행 (true/false, 기본: 자동 — 로컬 macOS 에서 Simulator.app 이 없으면 true)

앱 파일 위치:
  - apps/android/*.apk   (여러 개면 이름순 마지막 파일 사용)
  - apps/ios/*.app|.ipa|.zip
"""
import json
import os
import re
import subprocess
import sys
from dotenv import load_dotenv

# 환경변수 로드 (.env 파일)
load_dotenv()

# 프로젝트 루트 경로 자동 계산
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ── 앱 식별 정보 (SauceLabs My Demo App) ──
APP_NAME = "saucelabs-mydemoapp"
ENV_TYPE = APP_NAME  # conftest.py 호환용 (Allure environment.properties에 기록)

# SauceLabs My Demo App (네이티브) 패키지/번들 정보
# 출처: https://github.com/saucelabs/my-demo-app-android (iOS: my-demo-app-ios)
ANDROID_PACKAGE = "com.saucelabs.mydemoapp.android"
ANDROID_ACTIVITY = "com.saucelabs.mydemoapp.android.view.activities.SplashActivity"
IOS_BUNDLE_ID = "com.saucelabs.mydemo.app.ios"

# ── 앱 파일 자동 탐색 ──
def _find_app_in_folder(platform: str) -> str:
    """플랫폼별 폴더에서 앱 파일을 자동 탐색

    Args:
        platform: "android" 또는 "ios"

    Returns:
        탐색된 앱 파일의 절대 경로 (없으면 빈 문자열)

    탐색 규칙:
        - android: apps/android/ 하위 .apk
        - ios:     apps/ios/ 하위 .app, .ipa, .zip
        - 여러 개면 이름순 마지막(최신) 파일 사용
    """
    if platform == "android":
        folder = os.path.join(PROJECT_ROOT, "apps", "android")
        extensions = (".apk",)
    elif platform == "ios":
        folder = os.path.join(PROJECT_ROOT, "apps", "ios")
        extensions = (".app", ".ipa", ".zip")
    else:
        return ""

    if os.path.isdir(folder):
        candidates = [f for f in os.listdir(folder) if f.endswith(extensions)]
        if candidates:
            return os.path.join(folder, sorted(candidates)[-1])
    return ""

ANDROID_APP_PATH = _find_app_in_folder("android")
IOS_APP_PATH = _find_app_in_folder("ios")

# ── Android 환경변수 ──
ANDROID_UDID = os.getenv("ANDROID_UDID")
ANDROID_DEVICE_NAME = os.getenv("ANDROID_DEVICE_NAME", "Android Emulator")
ANDROID_PLATFORM_VERSION = os.getenv("ANDROID_PLATFORM_VERSION")

# ── Android Capabilities ──
ANDROID_CAPS = {
    "platformName": "Android",
    "automationName": "UiAutomator2",
    "deviceName": ANDROID_DEVICE_NAME,
    "app": ANDROID_APP_PATH,
    "appPackage": ANDROID_PACKAGE,
    "appActivity": ANDROID_ACTIVITY,
    "noReset": False,
    "fullReset": False,
    "newCommandTimeout": 300,
    "autoGrantPermissions": True,
    "adbExecTimeout": 60000,                    # ADB 명령 타임아웃 60초
    "appWaitDuration": 60000,                   # 앱 시작 대기 60초
    "uiautomator2ServerLaunchTimeout": 60000,   # UiAutomator2 서버 시작 60초
}

# 실물 디바이스 연결 시 udid 추가
if ANDROID_UDID:
    ANDROID_CAPS["udid"] = ANDROID_UDID

if ANDROID_PLATFORM_VERSION:
    ANDROID_CAPS["platformVersion"] = ANDROID_PLATFORM_VERSION

def _can_detect_local_xcode():
    """iOS 자동 판단(Simulator.app 유무·설치 런타임)이 가능한지 — macOS 이고 Appium 서버가 이 PC 에 있을 때만.

    판단은 pytest 를 돌리는 PC 에서 하므로, 서버가 다른 Mac(APPIUM_HOST)이면 그 Mac 의 Xcode 를 알 수 없다.
    """
    host = os.getenv("APPIUM_HOST", "127.0.0.1").strip().lower()
    return sys.platform == "darwin" and host in ("127.0.0.1", "localhost", "::1", "0.0.0.0")


def _simulator_app_exists():
    """현재 선택된 Xcode 에 Simulator.app(시뮬레이터 화면 창)이 들어 있는지 확인한다.

    XCUITest 드라이버는 헤드리스가 아니면 <xcode-select -p>/Applications/Simulator.app 으로 창을 띄운다.
    Xcode 27 에는 이 앱이 없다 (2026-11-26 실측). macOS 가 아니면(xcode-select 없음) False.
    """
    try:
        developer_dir = subprocess.run(
            ["xcode-select", "-p"], capture_output=True, text=True, timeout=5
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False
    return bool(developer_dir) and os.path.isdir(os.path.join(developer_dir, "Applications", "Simulator.app"))


def _ios_headless():
    """IOS_HEADLESS 해석 — 명시값(true/false 계열)이 우선, 미설정이면 자동 판단.

    자동: Simulator.app 이 있으면 창을 띄우고(기존 동작 유지), 없으면(Xcode 27) 헤드리스로 실행한다.
    없는데 창을 띄우려 하면 세션 시작 때 'Simulator.app does not exist' 로 실패한다.
    자동 판단을 할 수 없으면(macOS 아님·원격 서버) None → 키를 보내지 않아 드라이버 기본 동작을 따른다.
    tools/mcp/generate_capabilities.py 도 이 결과(IOS_CAPS)를 그대로 쓴다.
    """
    raw = (os.getenv("IOS_HEADLESS") or "").split("#")[0].strip().strip("\"'").lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    if raw:
        print(f"[WARN] IOS_HEADLESS='{raw}' 는 알 수 없는 값입니다 (true/false 사용) — 자동 판단으로 진행합니다")
    if not _can_detect_local_xcode():
        return None
    return not _simulator_app_exists()


def _detect_ios_version(device_name, udid=None):
    """설치된 iOS 런타임에서 버전을 고른다(예: "27.2"). 못 찾으면 None.

    udid 가 있으면 그 시뮬레이터의 런타임 버전(UDID 와 버전이 어긋나지 않게),
    없으면 device_name 시뮬레이터가 있는 런타임 중 가장 높은 버전.
    platformVersion 을 비워 두면 드라이버는 Xcode SDK 버전을 쓰는데, 그 버전 런타임이 설치돼 있지 않으면
    세션이 실패한다. 실제로 설치된 런타임에서 고르면 Xcode 와 런타임 버전이 달라도 동작한다.
    """
    if not _can_detect_local_xcode():
        return None
    try:
        output = subprocess.run(
            ["xcrun", "simctl", "list", "--json", "devices", "available"],
            capture_output=True, text=True, timeout=15,
        ).stdout
        runtimes = json.loads(output).get("devices", {})
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    versions = []
    for runtime_id, devices in runtimes.items():
        match = re.search(r"\.iOS-(\d+)-(\d+)", runtime_id)  # 예: com.apple.CoreSimulator.SimRuntime.iOS-27-2
        if not match:
            continue
        version = (int(match.group(1)), int(match.group(2)))
        for device in devices:
            if udid and device.get("udid") == udid:
                return "{}.{}".format(*version)  # 지정한 시뮬레이터의 런타임 버전
            if not udid and device.get("name") == device_name:
                versions.append(version)
    return "{}.{}".format(*max(versions)) if versions else None


# ── iOS Capabilities (Mac에서만 동작) ──
IOS_CAPS = {
    "platformName": "iOS",
    "automationName": "XCUITest",
    "deviceName": os.getenv("IOS_DEVICE_NAME", "iPhone 17"),
    "app": IOS_APP_PATH,
    "bundleId": IOS_BUNDLE_ID,
    "noReset": False,
    "fullReset": False,
    "newCommandTimeout": 300,
    # WebDriverAgent 기동 대기. 첫 세션은 WDA를 빌드·설치하느라 오래 걸려
    # 기본값(60초)으로는 'connect ECONNREFUSED 127.0.0.1:8100'으로 첫 테스트만 실패한다
    # (CI 첫 런 실측: 9 passed / 1 error — 실패한 건 첫 테스트뿐이었다).
    # 새 머신·CI처럼 WDA 캐시가 없는 환경을 위해 넉넉히 두고 재시도도 준다.
    "wdaLaunchTimeout": int(os.getenv("IOS_WDA_LAUNCH_TIMEOUT", "240000")),
    "wdaStartupRetries": int(os.getenv("IOS_WDA_STARTUP_RETRIES", "2")),
    "wdaStartupRetryInterval": 20000,
}

# 시뮬레이터 화면 창 — 자동 판단을 못 하면(원격 서버 등) 키를 보내지 않아 드라이버 기본(창 표시)을 따른다
_IOS_HEADLESS_VALUE = _ios_headless()
if _IOS_HEADLESS_VALUE is not None:
    IOS_CAPS["isHeadless"] = _IOS_HEADLESS_VALUE

# iOS 버전 — IOS_PLATFORM_VERSION 지정값 → 없으면 설치 런타임에서 자동 선택(IOS_UDID 가 있으면 그 시뮬의 버전)
# → 그것도 못 찾으면 비워 두어 드라이버가 Xcode SDK 버전을 쓰게 한다
_IOS_VERSION = os.getenv("IOS_PLATFORM_VERSION") or _detect_ios_version(IOS_CAPS["deviceName"], os.getenv("IOS_UDID"))
if _IOS_VERSION:
    IOS_CAPS["platformVersion"] = _IOS_VERSION

# 특정 시뮬레이터를 udid로 지정 (예: 여러 시뮬 부팅 시). 미설정이면 deviceName + iOS 버전으로 매칭
if os.getenv("IOS_UDID"):
    IOS_CAPS["udid"] = os.getenv("IOS_UDID")

# ── Appium 서버 ──
APPIUM_HOST = os.getenv("APPIUM_HOST", "127.0.0.1")
APPIUM_PORT = int(os.getenv("APPIUM_PORT", "4723"))

APPIUM_SERVER = {
    "host": APPIUM_HOST,
    "port": APPIUM_PORT,
}

def get_appium_server_url() -> str:
    """Appium 서버 URL 반환 (예: http://127.0.0.1:4723)"""
    return f"http://{APPIUM_SERVER['host']}:{APPIUM_SERVER['port']}"