ALTER TABLE Account ADD COLUMN IF NOT EXISTS EmployeeID INT UNIQUE REFERENCES Employee(EmployeeID) ON DELETE CASCADE;
ALTER TABLE Account DROP CONSTRAINT IF EXISTS account_role_check;
ALTER TABLE Account DROP CONSTRAINT IF EXISTS account_check;
ALTER TABLE Account DROP CONSTRAINT IF EXISTS account_portal_role;
ALTER TABLE Account ADD CONSTRAINT account_portal_role CHECK (
 (Role='admin' AND PassengerID IS NULL AND EmployeeID IS NULL) OR
 (Role='passenger' AND PassengerID IS NOT NULL AND EmployeeID IS NULL) OR
 (Role='employee' AND EmployeeID IS NOT NULL AND PassengerID IS NULL));
ALTER TABLE Aircraft ADD COLUMN IF NOT EXISTS BusinessCapacity INT NOT NULL DEFAULT 0 CHECK (BusinessCapacity >= 0 AND BusinessCapacity <= Capacity);
ALTER TABLE Flight ADD COLUMN IF NOT EXISTS EconomyFare DECIMAL(10,2) NOT NULL DEFAULT 18000 CHECK (EconomyFare > 0);
ALTER TABLE Flight ADD COLUMN IF NOT EXISTS BusinessFare DECIMAL(10,2) NOT NULL DEFAULT 32000 CHECK (BusinessFare > 0);
ALTER TABLE Booking ADD COLUMN IF NOT EXISTS CabinClass VARCHAR(12) NOT NULL DEFAULT 'Economy' CHECK (CabinClass IN ('Economy','Business'));
ALTER TABLE Booking ADD COLUMN IF NOT EXISTS RequestedSeat VARCHAR(5) NOT NULL DEFAULT '';
ALTER TABLE Booking ADD COLUMN IF NOT EXISTS FareAmount DECIMAL(10,2) CHECK (FareAmount > 0);
UPDATE Aircraft ac SET BusinessCapacity=GREATEST(0, LEAST(ac.Capacity/5, ac.Capacity-GREATEST(
 COALESCE((SELECT max(n) FROM (SELECT count(*) n FROM Flight f JOIN Booking b USING(FlightID)
 WHERE f.AircraftID=ac.AircraftID AND b.BookingStatus<>'Cancelled' GROUP BY f.FlightID) x),0),
 COALESCE((SELECT max(seat_position(t.SeatNumber)) FROM Flight f JOIN Booking b USING(FlightID)
 JOIN Ticket t USING(BookingID) WHERE f.AircraftID=ac.AircraftID),0))))
 WHERE BusinessCapacity=0 AND NOT EXISTS (SELECT 1 FROM Flight f JOIN Booking b USING(FlightID)
 WHERE f.AircraftID=ac.AircraftID AND b.CabinClass='Business');

CREATE OR REPLACE FUNCTION cabin_seat_ok(seat TEXT, cabin TEXT, cap INT, business INT) RETURNS BOOLEAN
LANGUAGE sql IMMUTABLE AS $$
 SELECT COALESCE(seat_position(seat) BETWEEN
 CASE WHEN cabin='Business' THEN cap-business+1 ELSE 1 END
 AND CASE WHEN cabin='Business' THEN cap ELSE cap-business END, FALSE)
$$;

CREATE OR REPLACE FUNCTION validate_booking_cabin() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE cap INT; business INT; ticket_seat TEXT;
BEGIN
 IF NEW.BookingStatus='Cancelled' THEN RETURN NEW; END IF;
 SELECT Capacity,BusinessCapacity INTO cap,business FROM Flight JOIN Aircraft USING(AircraftID) WHERE FlightID=NEW.FlightID;
 IF cap IS NULL THEN RETURN NEW; END IF;
 IF (SELECT count(*) FROM Booking WHERE FlightID=NEW.FlightID AND CabinClass=NEW.CabinClass
 AND BookingStatus<>'Cancelled' AND BookingID<>NEW.BookingID) >=
 (CASE WHEN NEW.CabinClass='Business' THEN business ELSE cap-business END) THEN
 RAISE EXCEPTION '% class is full.', NEW.CabinClass;
 END IF;
 SELECT SeatNumber INTO ticket_seat FROM Ticket WHERE BookingID=NEW.BookingID;
 IF ticket_seat IS NOT NULL AND (NOT cabin_seat_ok(ticket_seat,NEW.CabinClass,cap,business)
 OR (NEW.RequestedSeat<>'' AND ticket_seat<>NEW.RequestedSeat)) THEN
 RAISE EXCEPTION 'The existing ticket must match the requested seat and cabin.';
 END IF;
 IF NEW.RequestedSeat<>'' AND (NOT cabin_seat_ok(NEW.RequestedSeat,NEW.CabinClass,cap,business)
 OR EXISTS (SELECT 1 FROM Booking b LEFT JOIN Ticket t USING(BookingID) WHERE b.FlightID=NEW.FlightID
 AND b.BookingStatus<>'Cancelled' AND b.BookingID<>NEW.BookingID
 AND (b.RequestedSeat=NEW.RequestedSeat OR t.SeatNumber=NEW.RequestedSeat))) THEN
 RAISE EXCEPTION 'That seat is unavailable in the selected cabin.';
 END IF;
 RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION validate_ticket_cabin() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE reservation RECORD;
BEGIN
 SELECT b.*,ac.Capacity,ac.BusinessCapacity INTO reservation FROM Booking b JOIN Flight f USING(FlightID)
 JOIN Aircraft ac USING(AircraftID) WHERE b.BookingID=NEW.BookingID;
 IF NOT cabin_seat_ok(NEW.SeatNumber,reservation.CabinClass,reservation.Capacity,reservation.BusinessCapacity)
 OR (reservation.RequestedSeat<>'' AND reservation.RequestedSeat<>NEW.SeatNumber)
 OR EXISTS (SELECT 1 FROM Booking b WHERE b.FlightID=reservation.FlightID AND b.BookingID<>NEW.BookingID
 AND b.BookingStatus<>'Cancelled' AND b.RequestedSeat=NEW.SeatNumber) THEN
 RAISE EXCEPTION 'Choose an available seat matching the booking cabin and request.';
 END IF;
 RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION check_cabin_layout(flight_id INT, cap INT, business INT) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS (SELECT 1 FROM Booking b LEFT JOIN Ticket t USING(BookingID)
 WHERE b.FlightID=flight_id AND b.BookingStatus<>'Cancelled' AND
 ((b.RequestedSeat<>'' AND NOT cabin_seat_ok(b.RequestedSeat,b.CabinClass,cap,business))
 OR (t.SeatNumber IS NOT NULL AND NOT cabin_seat_ok(t.SeatNumber,b.CabinClass,cap,business))))
 OR EXISTS (SELECT 1 FROM Booking b WHERE b.FlightID=flight_id AND b.BookingStatus<>'Cancelled'
 GROUP BY b.CabinClass HAVING count(*)>CASE WHEN b.CabinClass='Business' THEN business ELSE cap-business END)
 THEN RAISE EXCEPTION 'The cabin layout cannot accommodate existing reservations and seats.'; END IF;
END $$;
CREATE OR REPLACE FUNCTION validate_aircraft_cabin() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE f RECORD;
BEGIN
 FOR f IN SELECT FlightID FROM Flight WHERE AircraftID=NEW.AircraftID LOOP
 PERFORM check_cabin_layout(f.FlightID,NEW.Capacity,NEW.BusinessCapacity);
 END LOOP;
 RETURN NEW;
END $$;
CREATE OR REPLACE FUNCTION validate_flight_cabin() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE ac RECORD;
BEGIN
 SELECT Capacity,BusinessCapacity INTO ac FROM Aircraft WHERE AircraftID=NEW.AircraftID;
 PERFORM check_cabin_layout(NEW.FlightID,ac.Capacity,ac.BusinessCapacity);
 RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS z_booking_cabin ON Booking;
CREATE TRIGGER z_booking_cabin BEFORE INSERT OR UPDATE ON Booking FOR EACH ROW EXECUTE FUNCTION validate_booking_cabin();
DROP TRIGGER IF EXISTS z_ticket_cabin ON Ticket;
CREATE TRIGGER z_ticket_cabin BEFORE INSERT OR UPDATE ON Ticket FOR EACH ROW EXECUTE FUNCTION validate_ticket_cabin();
DROP TRIGGER IF EXISTS z_aircraft_cabin ON Aircraft;
CREATE TRIGGER z_aircraft_cabin BEFORE UPDATE OF Capacity,BusinessCapacity ON Aircraft FOR EACH ROW EXECUTE FUNCTION validate_aircraft_cabin();
DROP TRIGGER IF EXISTS z_flight_cabin ON Flight;
CREATE TRIGGER z_flight_cabin BEFORE UPDATE OF AircraftID ON Flight FOR EACH ROW EXECUTE FUNCTION validate_flight_cabin();
