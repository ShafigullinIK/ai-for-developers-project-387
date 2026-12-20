import "@typespec/http";

using TypeSpec.Http;

@service(#{ title: "Call Calendar" })
namespace CallCalendar;

model HealthOk {
  @statusCode statusCode: 200;
  @body body: { status: "ok" };
}

model HealthUnavailable {
  @statusCode statusCode: 503;
  @body body: { status: "unavailable" };
}

@get
@route("/api/health")
op getHealth(): HealthOk | HealthUnavailable;

model CallType {
  id: string;
  name: string;
  durationMinutes: int32;
}

model CatalogCallType extends CallType {
  description: string;
}

model CallTypes {
  timeZone: string;
  callTypes: CatalogCallType[];
}

@get
@route("/api/call-types")
op listCallTypes(): CallTypes;

model CallTypeRequest {
  @minLength(1) @maxLength(64) @pattern("^[a-z0-9]+(-[a-z0-9]+)*$") id: string;
  @doc("From 1 to 150 characters after trimming surrounding whitespace.")
  name: string;
  @doc("From 1 to 1000 characters after trimming surrounding whitespace.")
  description: string;
  @doc("At most the length of the longest working interval in the weekly schedule.")
  @minValue(1) durationMinutes: int32;
}

model CallTypeCreated {
  @statusCode statusCode: 201;
  @body body: CatalogCallType;
}

@error
model CallTypeValidationError {
  @statusCode statusCode: 400;
  @body body: {
    message: string;
    errors?: {
      id?: string;
      name?: string;
      description?: string;
      durationMinutes?: string;
    };
  };
}

@error
model CallTypeConflict {
  @statusCode statusCode: 409;
  @body body: {
    message: string;
    errors: { id: string };
  };
}

@error
model CallTypeCsrfForbidden {
  @statusCode statusCode: 403;
  @header contentType: "text/html";
  @body body: string;
}

@post
@route("/api/call-types")
op createCallType(
  @doc("Django validates the owner form's CSRF token against the csrftoken cookie sent by the browser with same-origin requests.")
  @header("X-CSRFToken") csrfToken: string,
  @body callType: CallTypeRequest,
): CallTypeCreated | CallTypeValidationError | CallTypeCsrfForbidden | CallTypeConflict;

model AvailabilityDay {
  date: plainDate;
  startTimes: utcDateTime[];
}

model Availability {
  days: AvailabilityDay[];
}

@error
model UnknownCallType {
  @statusCode statusCode: 404;
  @body body: { message: string };
}

@get
@route("/api/availability")
op getAvailability(@query callTypeId: string): Availability | UnknownCallType;

model BookingRequest {
  @maxLength(64) callTypeId: string;
  startsAt: utcDateTime;
  @maxLength(150) name: string;
  @maxLength(254) email: string;
}

model BookingConfirmation {
  callType: CallType;
  startsAt: utcDateTime;
  endsAt: utcDateTime;
  timeZone: string;
}

model BookingCreated {
  @statusCode statusCode: 201;
  @body body: BookingConfirmation;
}

@error
model BookingValidationError {
  @statusCode statusCode: 400;
  @body body: {
    code: "invalid_request" | "invalid_fields" | "start_in_past";
    message: string;
    errors?: {
      callTypeId?: string;
      startsAt?: string;
      name?: string;
      email?: string;
    };
  };
}

@error
model BookingConflict {
  @statusCode statusCode: 409;
  @body body: { message: string };
}

@post
@route("/api/bookings")
op createBooking(@body booking: BookingRequest):
  BookingCreated | BookingValidationError | BookingConflict;

model UpcomingBooking {
  startsAt: utcDateTime;
  endsAt: utcDateTime;
  callType: {
    id: string;
    name: string | null;
  };
  guestName: string | null;
  guestEmail: string | null;
}

model UpcomingBookings {
  timeZone: string;
  bookings: UpcomingBooking[];
}

@get
@route("/api/bookings/upcoming")
op listUpcomingBookings(): UpcomingBookings;
