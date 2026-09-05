"""以临时命令替身验证质量入口的顺序、配置边界和失败传递。"""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
REQUIRED_ENV = {
    "DATABASE_URL": "postgresql+psycopg://test:test@127.0.0.1:1/test",
    "ANALYTICS_READER_DATABASE_URL": (
        "postgresql+psycopg://yitai_analytics_reader:test@127.0.0.1:1/test"
    ),
    "DEEPSEEK_API_KEY": "quality-test-fake-key",
    "DEEPSEEK_BASE_URL": "http://127.0.0.1:1",
    "DEEPSEEK_MODEL": "quality-test-model",
}
EXPECTED_STAGES = ["shell", "shell", "compose", "compileall", "py_compile", "pytest"]
FAKE_DRIVER = '''"""记录命令调用；除 Shell 语法检查外不执行真实工具。"""
import json
import os
from pathlib import Path
import subprocess
import sys

tool, *arguments = sys.argv[1:]
if tool == "sh":
    stage = "shell"
elif tool == "docker":
    stage = "compose"
else:
    stage = arguments[1]
entry = {
    "stage": stage,
    "args": arguments,
    "cwd": os.getcwd(),
    "env": {name: os.getenv(name) for name in (
        "DATABASE_URL", "ANALYTICS_READER_DATABASE_URL", "DEEPSEEK_API_KEY",
        "POSTGRES_PASSWORD", "DEEPSEEK_READ_TIMEOUT_SECONDS", "PYTEST_ADDOPTS",
    )},
}
with Path(os.environ["QUALITY_TEST_TRACE"]).open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(entry) + "\\n")
if stage == os.getenv("QUALITY_TEST_FAIL_STAGE"):
    sys.exit(19)
if tool == "sh":
    sys.exit(subprocess.run(["/bin/sh", *arguments], check=False).returncode)
sys.exit(0)
'''


@pytest.fixture
def quality_sandbox(tmp_path):
    """复制质量脚本到含空格的临时路径，替换外部工具以免递归跑真实测试。"""
    project = tmp_path / "quality project"
    scripts = project / "scripts"
    scripts.mkdir(parents=True)
    for name in ("quality", "compose-local"):
        shutil.copy2(PROJECT_ROOT / "scripts" / name, scripts / name)
    binary_directory = tmp_path / "bin"
    binary_directory.mkdir()
    driver = tmp_path / "fake_driver.py"
    driver.write_text(FAKE_DRIVER, encoding="utf-8")
    for tool in ("sh", "docker", "python"):
        wrapper = binary_directory / tool
        wrapper.write_text(
            "#!/bin/sh\nexec "
            + shlex.quote(sys.executable)
            + " "
            + shlex.quote(str(driver))
            + " "
            + shlex.quote(tool)
            + ' "$@"\n',
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
    trace = tmp_path / "trace.jsonl"
    environment = os.environ.copy()
    environment.update(REQUIRED_ENV)
    environment.update(
        PATH=str(binary_directory) + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"),
        QUALITY_TEST_TRACE=str(trace),
        PYTEST_ADDOPTS="-k intentionally_filter_everything",
        POSTGRES_PASSWORD="caller-password-sentinel",
        DEEPSEEK_READ_TIMEOUT_SECONDS="999",
    )
    environment.pop("QUALITY_TEST_FAIL_STAGE", None)
    return project, trace, environment


def _run_quality(sandbox, *arguments):
    """从项目外运行脚本并返回退出结果与替身记录，不连接任何数据库。"""
    project, trace, environment = sandbox
    result = subprocess.run(
        [str(project / "scripts" / "quality"), *arguments],
        cwd=project.parent,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    entries = [json.loads(line) for line in trace.read_text().splitlines()] if trace.exists() else []
    return result, entries


def test_quality_runs_fixed_checks_in_order_and_isolates_compose_env(quality_sandbox):
    """成功路径执行全量合同，配置解析的假值不污染随后的测试环境。"""
    result, entries = _run_quality(quality_sandbox)
    assert result.returncode == 0, result.stderr
    assert [entry["stage"] for entry in entries] == EXPECTED_STAGES
    assert all(entry["cwd"] == str(quality_sandbox[0]) for entry in entries)
    assert entries[0]["args"] == ["-n", "scripts/quality"]
    assert entries[1]["args"] == ["-n", "scripts/compose-local"]
    assert entries[2]["args"] == [
        "compose", "--env-file", "/dev/null", "-p", "yitai-quality",
        "-f", "compose.yaml", "config", "--quiet",
    ]
    assert entries[2]["env"]["DEEPSEEK_API_KEY"] == "quality-config-not-a-real-key"
    assert entries[2]["env"]["POSTGRES_PASSWORD"] == "quality_config_password"
    assert entries[2]["env"]["DEEPSEEK_READ_TIMEOUT_SECONDS"] == "30"
    assert entries[3]["args"] == ["-m", "compileall", "-q", "-f", "app", "tests"]
    assert entries[4]["args"] == ["-m", "py_compile", "scripts/smoke-compose"]
    assert entries[5]["args"] == ["-m", "pytest", "-q", "-ra", "-p", "no:cacheprovider", "tests"]
    assert entries[5]["env"]["PYTEST_ADDOPTS"] is None
    for name in ("DATABASE_URL", "ANALYTICS_READER_DATABASE_URL", "DEEPSEEK_API_KEY"):
        assert entries[5]["env"][name] == REQUIRED_ENV[name]
    assert entries[5]["env"]["POSTGRES_PASSWORD"] == "caller-password-sentinel"
    assert entries[5]["env"]["DEEPSEEK_READ_TIMEOUT_SECONDS"] == "999"


@pytest.mark.parametrize("stage", ["shell", "compose", "compileall", "py_compile", "pytest"])
def test_quality_preserves_failure_and_stops_later_commands(quality_sandbox, stage):
    """任一工具返回约定非零码后停止，后续成功不能掩盖失败。"""
    quality_sandbox[2]["QUALITY_TEST_FAIL_STAGE"] = stage
    result, entries = _run_quality(quality_sandbox)
    assert result.returncode == 19
    expected = EXPECTED_STAGES[:EXPECTED_STAGES.index(stage) + 1]
    assert [entry["stage"] for entry in entries] == expected


@pytest.mark.parametrize("name", list(REQUIRED_ENV))
@pytest.mark.parametrize("empty", [False, True])
def test_quality_rejects_missing_or_empty_config_before_tools(quality_sandbox, name, empty):
    """必需配置缺失或为空时立即拒绝，不靠 reader 跳过制造绿色。"""
    if empty:
        quality_sandbox[2][name] = ""
    else:
        quality_sandbox[2].pop(name)
    result, entries = _run_quality(quality_sandbox)
    assert result.returncode != 0
    assert name in result.stderr
    assert entries == []


def test_quality_rejects_test_selection_arguments(quality_sandbox):
    """统一质量入口不接受临时筛选参数；局部开发测试另用 pytest。"""
    result, entries = _run_quality(quality_sandbox, "-k", "one_test")
    assert result.returncode == 2
    assert entries == []
