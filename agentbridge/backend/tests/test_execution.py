import asyncio

from agentbridge.execution.shadow import AgentBridge, FlagStore, Mode


def original(x: int) -> int:
    return x * 2


def good_agent(x: int) -> int:
    return x * 2


def odd_agent(x: int) -> int:
    return x * 3


def broken_agent(x: int) -> int:
    raise RuntimeError("model unavailable")


def test_off_by_default_runs_only_original() -> None:
    calls = []
    bridge = AgentBridge()
    f = bridge.wrap("f", original, lambda x: calls.append(x))
    assert f(2) == 4 and calls == []


def test_shadow_returns_original_and_compares() -> None:
    bridge = AgentBridge()
    bridge.flags.set("f", Mode.SHADOW)
    f = bridge.wrap("f", original, odd_agent)
    assert f(2) == 4
    st = bridge.stats["f"]
    assert st.disagreements == 1 and st.agreements == 0


def test_shadow_swallows_agent_errors() -> None:
    bridge = AgentBridge()
    bridge.flags.set("f", Mode.SHADOW)
    assert bridge.wrap("f", original, broken_agent)(5) == 10
    assert bridge.stats["f"].agent_errors == 1


def test_primary_falls_back_then_auto_rolls_back() -> None:
    bridge = AgentBridge(max_consecutive_errors=2)
    bridge.flags.set("f", Mode.PRIMARY)
    f = bridge.wrap("f", original, broken_agent)
    assert f(1) == 2 and bridge.flags.get("f") is Mode.PRIMARY
    assert f(1) == 2 and bridge.flags.get("f") is Mode.OFF
    assert bridge.stats["f"].rolled_back


def test_primary_uses_agent_result_and_manual_rollback() -> None:
    bridge = AgentBridge()
    bridge.flags.set("f", Mode.PRIMARY)
    f = bridge.wrap("f", original, odd_agent)
    assert f(2) == 6
    bridge.rollback("f")
    assert f(2) == 4


def test_env_override(monkeypatch) -> None:
    store = FlagStore()
    monkeypatch.setenv(FlagStore.env_key("agentbridge.orders.process"), "shadow")
    assert store.get("agentbridge.orders.process") is Mode.SHADOW
    monkeypatch.setenv(FlagStore.env_key("agentbridge.orders.process"), "bogus")
    assert store.get("agentbridge.orders.process") is Mode.OFF


def test_async_wrapping() -> None:
    async def orig(x: int) -> int:
        return x + 1

    async def agent(x: int) -> int:
        return x + 1

    bridge = AgentBridge()
    bridge.flags.set("a", Mode.SHADOW)
    f = bridge.wrap("a", orig, agent)
    assert asyncio.run(f(1)) == 2
    assert bridge.stats["a"].agreements == 1
