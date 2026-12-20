import { listUpcomingBookings } from "./generated/sdk.gen";

async function showUpcomingBookings(): Promise<void> {
  const zone = document.querySelector<HTMLElement>("#upcoming-calendar-zone");
  const status = document.querySelector<HTMLElement>("#upcoming-bookings-status");
  const list = document.querySelector<HTMLOListElement>("#upcoming-bookings");
  if (!zone || !status || !list) {
    return;
  }

  try {
    const {
      data: { timeZone, bookings },
    } = await listUpcomingBookings({ baseUrl: window.location.origin, throwOnError: true });

    const date = new Intl.DateTimeFormat("ru-RU", {
      day: "numeric",
      month: "long",
      year: "numeric",
      timeZone,
    });
    const time = new Intl.DateTimeFormat("ru-RU", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone,
    });

    const items = document.createDocumentFragment();
    for (const booking of bookings) {
      const start = new Date(booking.startsAt);
      const end = new Date(booking.endsAt);
      const startDate = date.format(start);
      const endDate = date.format(end);
      const startTime = time.format(start);
      const endTime = time.format(end);
      const interval =
        startDate === endDate
          ? `${startDate} · ${startTime}–${endTime}`
          : `${startDate}, ${startTime} – ${endDate}, ${endTime}`;

      const item = document.createElement("li");
      item.textContent = [
        interval,
        booking.callType.name ?? booking.callType.id,
        booking.guestName ?? "Имя не указано",
        booking.guestEmail ?? "Email не указан",
      ].join(" · ");
      items.append(item);
    }

    zone.textContent = `Время календаря — ${timeZone}`;
    zone.hidden = false;
    list.replaceChildren(items);
    list.hidden = bookings.length === 0;
    status.textContent = list.hidden ? "Предстоящих встреч пока нет" : "";
  } catch {
    status.textContent = "Не удалось загрузить предстоящие встречи.";
  }
}

void showUpcomingBookings();
