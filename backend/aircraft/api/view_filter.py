"""What a player may see (PROJECT.md section 18.3, golden rules 5 and 6).

The player message is built from an allowed list: every field is copied by name from the player's
own jet. Nothing is ever removed from the full message, because then a field that somebody adds
later could leak. A new field stays hidden until it is written here.
"""

from aircraft.contracts.base import AircraftId
from aircraft.contracts.events import Event, EventName
from aircraft.contracts.live import PlayerAircraft, PlayerEvent, PlayerSnapshot
from aircraft.contracts.snapshot import Contact, Snapshot, Surfaces, TargetView

OWN_EVENTS: frozenset[EventName] = frozenset(
    {
        "waypoint_reached",
        "course_finished",
        "contact_found",
        "contact_lost",
        "carrier_link_lost",
        "carrier_link_restored",
        "fuel_low",
        "fuel_empty",
        "limit_exceeded",
        "left_map",
        "crashed",
    }
)
"""Allowed when they are about the player's own jet. `too_close` is missing on purpose: it would
tell the player about a jet that no radar has found."""


def player_snapshot(snapshot: Snapshot, aircraft_id: AircraftId) -> PlayerSnapshot:
    own = next(jet for jet in snapshot.aircraft if jet.id == aircraft_id)
    return PlayerSnapshot(
        type="player_state",
        version=1,
        seq=snapshot.seq,
        sim_time_s=snapshot.sim_time_s,
        own=PlayerAircraft(
            id=own.id,
            lat=own.lat,
            lon=own.lon,
            alt_m=own.alt_m,
            heading_deg=own.heading_deg,
            pitch_deg=own.pitch_deg,
            roll_deg=own.roll_deg,
            speed_mps=own.speed_mps,
            climb_mps=own.climb_mps,
            g=own.g,
            aoa_deg=own.aoa_deg,
            sideslip_deg=own.sideslip_deg,
            throttle=own.throttle,
            afterburner=own.afterburner,
            fuel_kg=own.fuel_kg,
            fuel_flow_kgps=own.fuel_flow_kgps,
            target=TargetView(
                alt_m=own.target.alt_m,
                heading_deg=own.target.heading_deg,
                speed_mps=own.target.speed_mps,
            ),
            waypoint=own.waypoint,
            surfaces=Surfaces(
                aileron_deg=own.surfaces.aileron_deg,
                elevator_deg=own.surfaces.elevator_deg,
                rudder_deg=own.surfaces.rudder_deg,
            )
            if own.surfaces
            else None,
            input_seq=own.input_seq,
        ),
        contacts=tuple(
            Contact(
                id=contact.id,
                source=contact.source,
                lat=contact.lat,
                lon=contact.lon,
                alt_m=contact.alt_m,
                age_s=contact.age_s,
                error_m=contact.error_m,
            )
            for contact in own.contacts
        ),
    )


def player_event(event: Event, aircraft_id: AircraftId) -> PlayerEvent | None:
    """None when the player may not know about it."""
    is_own = event.aircraft == aircraft_id and event.name in OWN_EVENTS
    if not is_own and event.name != "run_ended":
        return None
    return PlayerEvent(
        type="event", sim_time_s=event.sim_time_s, name=event.name, waypoint=event.waypoint
    )
