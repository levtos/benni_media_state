"""Ein vor dem Neustart laufender TV durchläuft keinen neuen Startschutz."""
import bms_logic as L


def test_restored_tv_is_released_at_once_and_stays_released():
    active, started = L.stabilize_tv_start(True, None, 100.0, was_on_before_restart=True)
    assert active is True
    assert L.stabilize_tv_start(True, started, 101.0)[0] is True


def test_restored_tv_overrides_a_running_window():
    assert L.stabilize_tv_start(True, 95.0, 100.0, was_on_before_restart=True)[0] is True


def test_restore_never_invents_a_running_tv():
    assert L.stabilize_tv_start(False, None, 100.0, was_on_before_restart=True) == (False, None)


def test_fresh_tv_start_is_still_protected():
    assert L.stabilize_tv_start(True, None, 100.0) == (False, 100.0)
