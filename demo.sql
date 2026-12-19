INSERT INTO Airline (AirlineName, Country) VALUES
('Pakistan International Airlines','Pakistan'),
('Airblue','Pakistan'),
('Emirates','United Arab Emirates');

INSERT INTO Airport (AirportName, City, Country) VALUES
('Islamabad International Airport','Islamabad','Pakistan'),
('Jinnah International Airport','Karachi','Pakistan'),
('Allama Iqbal International Airport','Lahore','Pakistan'),
('Dubai International Airport','Dubai','United Arab Emirates');

INSERT INTO Aircraft (AirlineID, Model, Capacity, BusinessCapacity) VALUES
(1,'Airbus A320',180,30),
(2,'Airbus A321',220,36),
(3,'Boeing 777',350,60);

INSERT INTO Flight (AircraftID, DepartureAirportID, ArrivalAirportID, DepartureTime, ArrivalTime, FlightStatus) VALUES
(1,1,2,'2027-01-05T08:00:00','2027-01-05T10:00:00','Scheduled'),
(2,2,3,'2027-01-06T12:00:00','2027-01-06T13:45:00','Scheduled'),
(3,4,1,'2027-01-07T03:00:00','2027-01-07T07:00:00','Delayed'),
(1,3,1,'2027-01-08T18:00:00','2027-01-08T19:00:00','Scheduled');

INSERT INTO Person (FullName, Email, Phone) VALUES
('Ali Khan','ali@example.com','0300-0000001'),
('Sara Ahmed','sara@example.com','0300-0000002'),
('Usman Tariq','usman@example.com','0300-0000003'),
('Ayesha Noor','ayesha@example.com','0300-0000004'),
('Bilal Raza','bilal@example.com','0300-0000005'),
('Hina Malik','hina@example.com','0300-0000006');

INSERT INTO Passenger (PassengerID, PassportNo) VALUES
(1,'PK0000001'),(2,'PK0000002'),(3,'PK0000003'),(4,'PK0000004');

INSERT INTO Employee (EmployeeID, AirlineID, JobTitle, Salary) VALUES
(5,1,'Pilot',450000),(6,2,'Cabin Crew',120000);

INSERT INTO Booking (PassengerID, FlightID, BookingDate, BookingStatus) VALUES
(1,1,'2026-12-01','Confirmed'),
(2,1,'2026-12-02','Confirmed'),
(3,2,'2026-12-03','Pending'),
(4,3,'2026-12-04','Confirmed'),
(1,4,'2026-12-05','Cancelled');

INSERT INTO Ticket (BookingID, SeatNumber, IssueDate) VALUES
(1,'12A','2026-12-01'),
(2,'12B','2026-12-02'),
(4,'3C','2026-12-04');

INSERT INTO Payment (BookingID, Amount, PaymentMethod, PaymentStatus) VALUES
(1,18500,'Card','Paid'),
(2,18500,'Cash','Paid'),
(3,14000,'Bank Transfer','Pending'),
(4,65000,'Card','Paid');
