import json

from tm_rt.sinks import KafkaSink


class FakeProducer:
    """Stands in for confluent_kafka.Producer; the first produce() fails with a full queue."""

    def __init__(self):
        self.sent = []
        self.polls = []
        self._full_once = True

    def produce(self, topic, key=None, value=None, on_delivery=None):
        if self._full_once:
            self._full_once = False
            raise BufferError("Local: Queue full")
        self.sent.append((topic, key, value))

    def poll(self, timeout):
        self.polls.append(timeout)
        return 0

    def flush(self, timeout):
        return 0


def test_kafka_sink_encodes_and_retries_when_queue_is_full():
    fake = FakeProducer()
    sink = KafkaSink("unused:9092", producer=fake)
    sink.send("tm.positions.v1", "10156", {"vehicle_id": "10156", "lat": 4.58, "route": "Bolívar"})
    sink.flush()

    topic, key, value = fake.sent[0]
    assert topic == "tm.positions.v1"
    assert key == b"10156"
    assert json.loads(value) == {"vehicle_id": "10156", "lat": 4.58, "route": "Bolívar"}
    assert 0.5 in fake.polls  # waited once because the queue was full


def test_producer_config_is_idempotent():
    assert KafkaSink.CONFIG["enable.idempotence"] is True
    assert KafkaSink.CONFIG["acks"] == "all"
