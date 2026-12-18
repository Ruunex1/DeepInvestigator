"""Thread policy is opt-in, ordered, and rejects incompatible process state."""

from types import SimpleNamespace

import pytest

from deepinvestigator.torch_runtime import configure_cpu_torch


def fake_torch(*, fail: bool = False) -> SimpleNamespace:
    calls: list[tuple[str, int]] = []
    state = {"interop": 0}

    def set_interop(value: int) -> None:
        calls.append(("interop", value))
        if fail:
            raise RuntimeError("parallel work already started")
        state["interop"] = value

    def set_intra(value: int) -> None:
        calls.append(("intra", value))

    return SimpleNamespace(
        calls=calls,
        set_num_interop_threads=set_interop,
        get_num_interop_threads=lambda: state["interop"],
        set_num_threads=set_intra,
    )


def test_interop_is_configured_once_before_intra() -> None:
    torch = fake_torch()
    configure_cpu_torch(torch, threads=4)
    configure_cpu_torch(torch, threads=4)
    configure_cpu_torch(torch, threads=4)
    assert torch.calls == [("interop", 1), ("intra", 4), ("intra", 4), ("intra", 4)]


def test_conflicting_existing_runtime_fails_explicitly() -> None:
    torch = fake_torch(fail=True)
    with pytest.raises(RuntimeError, match="torch_interop_configuration_conflict"):
        configure_cpu_torch(torch, threads=4)
    assert torch.calls == [("interop", 1)]


def test_requested_interop_change_fails_explicitly() -> None:
    torch = fake_torch()
    configure_cpu_torch(torch, threads=4)
    with pytest.raises(RuntimeError, match="torch_interop_configuration_conflict"):
        configure_cpu_torch(torch, threads=4, interop_threads=2)
