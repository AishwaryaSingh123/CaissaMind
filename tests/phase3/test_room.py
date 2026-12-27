"""
TECHNICAL: Tests for backend.services.room_service covering room creation,
           code lookup, guest joining, leaving, and capacity limits.
PLAIN ENGLISH: Verifies multiplayer room management and lifecycle.
Phase: 3 | Sprint: 9
"""
import pytest
from backend.services.room_service import (
    create_room,
    find_room,
    join_room,
    leave_room
)


def test_create_and_find_room():
    room = create_room(host_id="user_123", time_control="5+3")
    assert room.hostId == "user_123"
    assert room.settings.timeControl == "5+3"
    assert len(room.code) == 8

    found = find_room(room.code)
    assert found is not None
    assert found.roomId == room.roomId


def test_join_room_success():
    room = create_room(host_id="host_1")
    joined = join_room(room.code, guest_id="guest_1")
    assert joined.guestId == "guest_1"
    assert joined.status == "active"


def test_join_room_already_occupied():
    room = create_room(host_id="host_1")
    join_room(room.code, guest_id="guest_1")
    with pytest.raises(ValueError, match="already has two players"):
        join_room(room.code, guest_id="guest_2")


def test_join_nonexistent_room():
    with pytest.raises(ValueError, match="Room was not found"):
        join_room("NONEXIST", guest_id="guest_1")


def test_leave_room_guest():
    room = create_room(host_id="host_1")
    join_room(room.code, guest_id="guest_1")
    updated = leave_room(room.roomId, "guest_1")
    assert updated.guestId is None
    assert updated.status == "waiting"


def test_leave_room_host_closes():
    room = create_room(host_id="host_1")
    leave_room(room.roomId, "host_1")
    assert find_room(room.code) is None
