"""Apache Kafka producer/consumer transport for GridSmart 200-flat virtual smart meters."""

from __future__ import annotations

import contextlib
import json
import os
import queue
from collections import deque
from typing import Any

from pydantic import BaseModel, Field

from gridsmart.logging import get_logger

logger = get_logger("final_building.realtime_kafka")

TOPIC_METER_READINGS = "gridsmart.meter.readings"
TOPIC_DEMAND_EVENTS = "gridsmart.demand.events"


class MeterReadingEvent(BaseModel):
    """Validated virtual smart-meter reading event."""

    event_id: str
    meter_id: str
    flat_id: str
    flat_number: str
    timestamp: str
    power_kw: float = Field(ge=0.0)
    interval_seconds: int = Field(ge=1, le=3600)
    energy_kwh: float = Field(ge=0.0)
    active_appliances: int = Field(ge=0)
    meter_status: str = "ACTIVE"
    source: str = "VIRTUAL_SMART_METER"
    is_simulated: bool = True
    appliance_states: list[dict[str, Any]] = Field(default_factory=list)


class KafkaMeterStream:
    """Streams virtual smart-meter events via Apache Kafka with clean in-memory fallback."""

    def __init__(self, bootstrap_servers: str | None = None) -> None:
        self.bootstrap_servers = bootstrap_servers or os.getenv(
            "KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:9092"
        )
        self._producer: Any | None = None
        self._consumer: Any | None = None
        self._transport_mode = "in_memory_fallback"
        self._fallback_queues: dict[str, queue.Queue[str]] = {
            TOPIC_METER_READINGS: queue.Queue(maxsize=20_000),
            TOPIC_DEMAND_EVENTS: queue.Queue(maxsize=2_000),
        }
        self._seen_event_ids: deque[str] = deque(maxlen=10_000)
        self._seen_set: set[str] = set()
        self._init_kafka()

    def _init_kafka(self) -> None:
        try:
            from confluent_kafka import Consumer, Producer  # type: ignore[import-not-found]

            prod = Producer(
                {
                    "bootstrap.servers": self.bootstrap_servers,
                    "socket.timeout.ms": 500,
                    "message.timeout.ms": 1000,
                }
            )
            # Fast metadata probe (0.4s) so startup never blocks when Docker is stopped
            prod.list_topics(timeout=0.4)
            cons = Consumer(
                {
                    "bootstrap.servers": self.bootstrap_servers,
                    "group.id": "gridsmart-realtime-monitor",
                    "auto.offset.reset": "latest",
                    "enable.auto.commit": True,
                }
            )
            cons.subscribe([TOPIC_METER_READINGS])
            self._producer = prod
            self._consumer = cons
            self._transport_mode = "kafka"
            logger.info("kafka_stream_connected", extra={"brokers": self.bootstrap_servers})
        except Exception as exc:
            self._producer = None
            self._consumer = None
            self._transport_mode = "in_memory_fallback"
            logger.info(
                "kafka_broker_unavailable_using_fallback",
                extra={"brokers": self.bootstrap_servers, "reason": str(exc)},
            )

    @property
    def transport_mode(self) -> str:
        return self._transport_mode

    def publish_reading(self, event: MeterReadingEvent) -> None:
        payload = event.model_dump_json()
        if self._producer is not None:
            try:
                self._producer.produce(
                    TOPIC_METER_READINGS,
                    key=event.flat_id.encode("utf-8"),
                    value=payload.encode("utf-8"),
                )
                return
            except Exception as exc:
                logger.warning("kafka_produce_failed_fallback", extra={"error": str(exc)})
                self._transport_mode = "in_memory_fallback"

        q = self._fallback_queues[TOPIC_METER_READINGS]
        if q.full():
            with contextlib.suppress(queue.Empty):
                q.get_nowait()
        q.put_nowait(payload)

    def flush(self) -> None:
        if self._producer is not None:
            try:
                self._producer.flush(timeout=0.5)
            except Exception as exc:
                logger.debug("kafka_flush_skipped", extra={"reason": str(exc)})

    def publish_event(self, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload)
        if self._producer is not None:
            try:
                self._producer.produce(
                    TOPIC_DEMAND_EVENTS,
                    key=str(payload.get("event_id", "building")).encode("utf-8"),
                    value=raw.encode("utf-8"),
                )
                self._producer.flush(timeout=0.3)
                return
            except Exception as exc:
                logger.debug("kafka_event_fallback", extra={"reason": str(exc)})
        q = self._fallback_queues[TOPIC_DEMAND_EVENTS]
        if q.full():
            with contextlib.suppress(queue.Empty):
                q.get_nowait()
        q.put_nowait(raw)

    def _record_event_id(self, event_id: str) -> bool:
        if event_id in self._seen_set:
            return False
        if len(self._seen_event_ids) == self._seen_event_ids.maxlen:
            oldest = self._seen_event_ids.popleft()
            self._seen_set.discard(oldest)
        self._seen_event_ids.append(event_id)
        self._seen_set.add(event_id)
        return True

    def consume_readings(self, max_messages: int = 250) -> list[MeterReadingEvent]:
        """Consume validated, deduplicated meter readings."""
        out: list[MeterReadingEvent] = []
        if self._consumer is not None:
            try:
                msgs = self._consumer.consume(num_messages=max_messages, timeout=0.15)
                for m in msgs:
                    if m is None or m.error():
                        continue
                    evt = MeterReadingEvent.model_validate_json(m.value().decode("utf-8"))
                    if self._record_event_id(evt.event_id):
                        out.append(evt)
                if out:
                    return out
            except Exception as exc:
                logger.warning("kafka_consume_failed_fallback", extra={"error": str(exc)})

        q = self._fallback_queues[TOPIC_METER_READINGS]
        while len(out) < max_messages:
            try:
                raw = q.get_nowait()
            except queue.Empty:
                break
            evt = MeterReadingEvent.model_validate_json(raw)
            if self._record_event_id(evt.event_id):
                out.append(evt)
        return out
