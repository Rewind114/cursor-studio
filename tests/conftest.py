"""Explicit simulated approvals for synthetic, temporary quick projects only."""

import pytest


@pytest.fixture
def finish_static_quick(tmp_path):
    def finish(svc, name):
        assert svc.projects_root == tmp_path.resolve()
        for gate in ("planned", "pilot_approved", "static_approved"):
            assert not svc.get_project_status(name)["valid_gates"][gate]
            svc.approve_stage(name, gate, confirmed=True)
            result = svc.advance_quick(name)
        assert result["verification"]["overall_passed"]
        return result
    return finish
