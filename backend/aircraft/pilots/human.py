"""A person with a keyboard or a gamepad. The browser sends the commands, this keeps the newest."""

from aircraft.contracts.commands import AssistCommand, ControlCommand
from aircraft.control.flight_controller import AssistTarget
from aircraft.pilots.base import Decision, Observation
from aircraft.simulation.jsbsim_engine import Controls

SILENCE_S = 0.5  # PROJECT.md section 13.1

HumanCommand = ControlCommand | AssistCommand


class HumanPilot:
    """Asked at every step. When no command arrives for half a second, it levels the wings."""

    def __init__(self) -> None:
        self.reset(0)

    def reset(self, seed: int) -> None:
        """A person needs no seed."""
        self._command: HumanCommand | None = None
        self._is_new = False
        self._heard_at_s = 0.0
        self._level_speed_mps: float | None = None
        self.applied_seq: int | None = None
        """The newest command that the jet follows. The page uses it to measure the delay."""

    def receive(self, command: HumanCommand) -> None:
        """Keep the newest command. One that was overtaken on the way is ignored."""
        if self._command is None or command.input_seq > self._command.input_seq:
            self._command = command
            self._is_new = True

    def decide(self, observation: Observation) -> Decision:
        now, own = observation.own.sim_time_s, observation.own
        if self._is_new:
            self._is_new = False
            self._heard_at_s = now
        command = self._command
        self.applied_seq = command.input_seq if command is not None else None
        if command is None or now - self._heard_at_s > SILENCE_S:
            if self._level_speed_mps is None:
                self._level_speed_mps = own.speed_mps
            return AssistTarget(bank_deg=0, climb_mps=0, speed_mps=self._level_speed_mps)

        self._level_speed_mps = None
        if isinstance(command, AssistCommand):
            return AssistTarget(command.bank_deg, command.climb_mps, command.speed_mps)
        # The browser means: positive pitch is nose up, positive yaw is nose right. JSBSim has the
        # opposite sign for both.
        return Controls(
            aileron=command.roll,
            elevator=-command.pitch,
            rudder=-command.yaw,
            throttle=command.throttle,
        )
