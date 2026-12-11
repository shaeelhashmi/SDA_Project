"""State Pattern: explicit lifecycle state machines for Events and Registrations."""


class InvalidStateTransition(ValueError):
    pass


class EventStateMachine:
    ALLOWED_TRANSITIONS = {
        "Draft": {"Submitted", "Cancelled"},
        "Submitted": {"Approved", "Draft", "Cancelled"},  # Draft = Rejected back to draft
        "Approved": {"Published", "Cancelled"},
        "Published": {"Submitted", "Completed", "Cancelled"},  # Submitted = Material change re-approval
        "Completed": set(),
        "Cancelled": set(),
    }

    @classmethod
    def ensure_transition(cls, current: str, target: str) -> None:
        allowed = cls.ALLOWED_TRANSITIONS.get(current, set())
        if target not in allowed:
            raise InvalidStateTransition(
                f"Cannot transition event from '{current}' to '{target}'. Allowed: {sorted(allowed)}"
            )


class RegistrationStateMachine:
    ALLOWED_TRANSITIONS = {
        "Confirmed": {"Cancelled", "Attended", "NoShow"},
        "Waitlisted": {"Offered", "Cancelled"},
        "Offered": {"Confirmed", "Cancelled", "Expired"},
        "Attended": {"Confirmed"},  # Only via explicit attendance correction
        "NoShow": {"Attended"},  # Only via explicit attendance correction
        "Cancelled": set(),
        "Expired": set(),
    }

    @classmethod
    def ensure_transition(cls, current: str, target: str) -> None:
        allowed = cls.ALLOWED_TRANSITIONS.get(current, set())
        if target not in allowed:
            raise InvalidStateTransition(
                f"Cannot transition registration from '{current}' to '{target}'. Allowed: {sorted(allowed)}"
            )
