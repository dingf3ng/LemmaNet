"""CLI backend selection and cleanup tests."""

import argparse
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

import main
from backend.coqpyt_backend import CoqPytBackend
from backend.factory import UnknownBackendError, create_backend
from backend.fake_backend import FakeProverBackend
from backend.prover_backend import LifecycleState
from utils.config import ProofAgentConfig


def run(coroutine):
    return asyncio.run(coroutine)


def make_args(source: Path):
    return argparse.Namespace(
        proof_file=str(source),
        theorem="demo_theorem",
        backend=None,
        library_path=None,
        coqproject_option=None,
        workspace=None,
        plan=None,
        local_session_caching=False,
        interactive=False,
        save_proof=None,
        overwrite=False,
        max_steps=None,
        log_level=None,
        config=None,
    )


class HistoryDouble:
    def save_history(self):
        return None


class ContextDouble:
    def __init__(self, **options):
        self.backend = options["backend"]
        self.backend_state = options["initial_state"]
        self.chat_session = SimpleNamespace(messages=[], current_plan="")
        self.tactic_history = HistoryDouble()
        self.enable_history_context = False
        self.enable_context_search = False


def source_file(tmp_path: Path) -> Path:
    source = tmp_path / "demo.v"
    source.write_text(
        "Lemma demo_theorem : True.\nProof. Admitted.\n",
        encoding="utf-8",
    )
    return source


def test_factory_keeps_rocq_as_default_and_forwards_project_options(tmp_path):
    library = tmp_path / "library"
    library.mkdir()
    backend = create_backend(
        "rocq",
        timeout=17,
        library_paths=({"path": "library", "name": "Demo"},),
        coqproject_extra_options=("-arg -w",),
        workspace=tmp_path,
    )
    assert isinstance(backend, CoqPytBackend)
    assert backend._timeout == 17
    assert backend._library_paths[0].path == library.resolve()
    assert backend._coqproject_extra_options == ("-arg -w",)


@pytest.mark.parametrize("name", ["lean", "isabelle", "unknown"])
def test_factory_rejects_unimplemented_backends(name):
    with pytest.raises(UnknownBackendError):
        create_backend(name)


def test_initialize_and_cleanup_use_selected_backend(tmp_path):
    source = source_file(tmp_path)
    config = ProofAgentConfig.default()
    config.enable_recording = False
    captured = {}
    backend = FakeProverBackend()

    def builder(name, **options):
        captured["name"] = name
        captured.update(options)
        return backend

    components = run(
        main.initialize_components(
            make_args(source),
            config,
            SimpleNamespace(info=lambda *_args: None),
            backend_builder=builder,
            context_manager_factory=ContextDouble,
        )
    )
    assert captured["name"] == "rocq"
    assert components["controller"].backend is backend
    assert backend.lifecycle is LifecycleState.OPEN

    logger = SimpleNamespace(warning=lambda *_args: None)
    run(main.cleanup_components(components, logger))
    assert backend.lifecycle is LifecycleState.CLOSED


def test_partial_construction_failure_closes_backend(tmp_path):
    source = source_file(tmp_path)
    config = ProofAgentConfig.default()
    backend = FakeProverBackend()

    def builder(_name, **_options):
        return backend

    def fail_context(**_options):
        raise RuntimeError("construction failed")

    with pytest.raises(RuntimeError):
        run(
            main.initialize_components(
                make_args(source),
                config,
                SimpleNamespace(info=lambda *_args: None),
                backend_builder=builder,
                context_manager_factory=fail_context,
            )
        )
    assert backend.lifecycle is LifecycleState.CLOSED


def test_cli_exposes_only_implemented_backend_choices():
    parser_result = main.parse_arguments(["demo.v", "--backend", "rocq"])
    assert parser_result.backend == "rocq"
    with pytest.raises(SystemExit):
        main.parse_arguments(["demo.v", "--backend", "lean"])


def test_cancellation_releases_backend(tmp_path, monkeypatch):
    source = source_file(tmp_path)
    config = ProofAgentConfig.default()
    config.enable_recording = False
    config.output_dir = str(tmp_path / "output")
    config.log_file = str(tmp_path / "cancel.log")
    backend = FakeProverBackend()
    identity = main.TheoremIdentity(
        main.SourceLocation(source, tmp_path), "demo_theorem"
    )
    run(backend.open(identity))

    class ControllerDouble:
        tactic_history = HistoryDouble()

        async def prove_theorem(self, _name):
            await asyncio.Event().wait()

    async def initialize(*_args, **_kwargs):
        return {
            "backend": backend,
            "controller": ControllerDouble(),
            "chat_session": SimpleNamespace(),
        }

    monkeypatch.setattr(main, "initialize_components", initialize)
    monkeypatch.setattr(main, "print_initial_state", lambda *_args: None)

    async def scenario():
        task = asyncio.create_task(
            main.run_cli(make_args(source), config)
        )
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    run(scenario())
    assert backend.lifecycle is LifecycleState.CLOSED
