ALTER TABLE Flight ADD COLUMN IF NOT EXISTS StatusNote VARCHAR(180) NOT NULL DEFAULT '';

/* Serialize operational changes before checking cross-table invariants. */
CREATE OR REPLACE FUNCTION lock_airline_operations() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(621314);
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION validate_booking() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    max_seats INT;
BEGIN
    IF TG_OP = 'UPDATE' AND EXISTS (SELECT 1 FROM Ticket WHERE BookingID = OLD.BookingID)
       AND (NEW.FlightID <> OLD.FlightID OR NEW.PassengerID <> OLD.PassengerID
            OR NEW.BookingStatus <> 'Confirmed') THEN
        RAISE EXCEPTION 'Remove the issued ticket before changing the flight, passenger or confirmed status.';
    END IF;
    IF NEW.BookingStatus = 'Cancelled' THEN
        RETURN NEW;
    END IF;
    SELECT ac.Capacity INTO max_seats FROM Flight f JOIN Aircraft ac USING (AircraftID)
        WHERE f.FlightID = NEW.FlightID;
    IF max_seats IS NULL THEN
        RETURN NEW;
    END IF;
    IF (TG_OP = 'INSERT' OR NEW.FlightID <> OLD.FlightID OR OLD.BookingStatus = 'Cancelled')
       AND EXISTS (SELECT 1 FROM Flight WHERE FlightID = NEW.FlightID
                   AND FlightStatus NOT IN ('Scheduled','Delayed')) THEN
        RAISE EXCEPTION 'This flight does not accept new reservations.';
    END IF;
    IF (SELECT count(*) FROM Booking WHERE FlightID = NEW.FlightID
          AND BookingStatus <> 'Cancelled' AND BookingID <> NEW.BookingID) >= max_seats THEN
        RAISE EXCEPTION 'This flight is full. Choose another flight.';
    END IF;
    IF EXISTS (SELECT 1 FROM Booking WHERE FlightID = NEW.FlightID
               AND PassengerID = NEW.PassengerID AND BookingStatus <> 'Cancelled'
               AND BookingID <> NEW.BookingID) THEN
        RAISE EXCEPTION 'This passenger already has an active booking for this flight.';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION seat_position(seat TEXT) RETURNS INT
LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT CASE WHEN seat ~ '^[1-9][0-9]{0,3}[A-F]$'
        THEN (substring(seat FROM '^[0-9]+')::int - 1) * 6 + ascii(right(seat,1)) - 64
        ELSE NULL END
$$;

CREATE OR REPLACE FUNCTION validate_ticket() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    flight_id INT;
    booking_status TEXT;
    max_seats INT;
BEGIN
    SELECT b.FlightID, b.BookingStatus, ac.Capacity
        INTO flight_id, booking_status, max_seats
    FROM Booking b JOIN Flight f USING (FlightID) JOIN Aircraft ac USING (AircraftID)
    WHERE b.BookingID = NEW.BookingID;
    IF booking_status IS DISTINCT FROM 'Confirmed' THEN
        RAISE EXCEPTION 'Confirm the booking before issuing a ticket.';
    END IF;
    NEW.SeatNumber := upper(trim(NEW.SeatNumber));
    IF seat_position(NEW.SeatNumber) IS NULL OR seat_position(NEW.SeatNumber) > max_seats THEN
        RAISE EXCEPTION 'This seat is outside the aircraft capacity.';
    END IF;
    IF EXISTS (SELECT 1 FROM Ticket t JOIN Booking b USING (BookingID)
               WHERE b.FlightID = flight_id AND b.BookingStatus <> 'Cancelled'
               AND t.SeatNumber = NEW.SeatNumber AND t.TicketID <> NEW.TicketID) THEN
        RAISE EXCEPTION 'This seat has already been assigned on this flight.';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION validate_flight_capacity() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    max_seats INT;
BEGIN
    IF NEW.AircraftID = OLD.AircraftID THEN
        RETURN NEW;
    END IF;
    SELECT Capacity INTO max_seats FROM Aircraft WHERE AircraftID=NEW.AircraftID;
    IF (SELECT count(*) FROM Booking WHERE FlightID=OLD.FlightID AND BookingStatus <> 'Cancelled') > max_seats
       OR EXISTS (SELECT 1 FROM Ticket t JOIN Booking b USING (BookingID) WHERE b.FlightID=OLD.FlightID
                  AND b.BookingStatus <> 'Cancelled' AND seat_position(t.SeatNumber) > max_seats) THEN
        RAISE EXCEPTION 'The replacement aircraft cannot accommodate the current reservations or seats.';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION validate_aircraft_capacity() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.Capacity >= OLD.Capacity THEN
        RETURN NEW;
    END IF;
    IF EXISTS (SELECT 1 FROM Flight f JOIN Booking b USING (FlightID)
               WHERE f.AircraftID=OLD.AircraftID AND b.BookingStatus <> 'Cancelled'
               GROUP BY f.FlightID HAVING count(*) > NEW.Capacity)
       OR EXISTS (SELECT 1 FROM Flight f JOIN Booking b USING (FlightID) JOIN Ticket t USING (BookingID)
                  WHERE f.AircraftID=OLD.AircraftID AND b.BookingStatus <> 'Cancelled'
                  AND seat_position(t.SeatNumber) > NEW.Capacity) THEN
        RAISE EXCEPTION 'The new capacity is below current reservations or assigned seats.';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS booking_ops_lock ON Booking;
CREATE TRIGGER booking_ops_lock BEFORE INSERT OR UPDATE OR DELETE ON Booking
FOR EACH STATEMENT EXECUTE FUNCTION lock_airline_operations();
DROP TRIGGER IF EXISTS ticket_ops_lock ON Ticket;
CREATE TRIGGER ticket_ops_lock BEFORE INSERT OR UPDATE OR DELETE ON Ticket
FOR EACH STATEMENT EXECUTE FUNCTION lock_airline_operations();
DROP TRIGGER IF EXISTS flight_ops_lock ON Flight;
CREATE TRIGGER flight_ops_lock BEFORE INSERT OR UPDATE OR DELETE ON Flight
FOR EACH STATEMENT EXECUTE FUNCTION lock_airline_operations();
DROP TRIGGER IF EXISTS aircraft_ops_lock ON Aircraft;
CREATE TRIGGER aircraft_ops_lock BEFORE INSERT OR UPDATE OR DELETE ON Aircraft
FOR EACH STATEMENT EXECUTE FUNCTION lock_airline_operations();

DROP TRIGGER IF EXISTS check_booking_rules ON Booking;
CREATE TRIGGER check_booking_rules BEFORE INSERT OR UPDATE ON Booking
FOR EACH ROW EXECUTE FUNCTION validate_booking();
DROP TRIGGER IF EXISTS check_ticket_rules ON Ticket;
CREATE TRIGGER check_ticket_rules BEFORE INSERT OR UPDATE ON Ticket
FOR EACH ROW EXECUTE FUNCTION validate_ticket();
DROP TRIGGER IF EXISTS check_flight_aircraft ON Flight;
CREATE TRIGGER check_flight_aircraft BEFORE UPDATE OF AircraftID ON Flight
FOR EACH ROW EXECUTE FUNCTION validate_flight_capacity();
DROP TRIGGER IF EXISTS check_aircraft_capacity ON Aircraft;
CREATE TRIGGER check_aircraft_capacity BEFORE UPDATE OF Capacity ON Aircraft
FOR EACH ROW EXECUTE FUNCTION validate_aircraft_capacity();
