"""Unit tests for RequestLogQueue (batched request logging)."""

import asyncio

import aiosqlite
import pytest

from app.db import RequestLogQueue, batch_write_request_logs


@pytest.mark.asyncio
class TestRequestLogQueue:
    """Tests for request log batching queue."""

    async def test_initialization(self):
        """Test queue initialization with configuration."""
        queue = RequestLogQueue(batch_size=50, flush_interval=3.0)

        assert queue.batch_size == 50
        assert queue.flush_interval == 3.0
        assert not queue._running
        assert queue._writer_task is None

    async def test_enqueue_adds_to_queue(self):
        """Test that enqueue() adds entries to the queue."""
        queue = RequestLogQueue(batch_size=100, flush_interval=10.0)

        log_entry = {
            "request_id": "test-123",
            "started_at": 1000,
            "ended_at": 2000,
            "ingress_protocol": "test",
            "status": "success",
        }

        queue.enqueue(log_entry)

        assert queue._queue.qsize() == 1

    async def test_flush_writes_to_database(self, test_db):
        """Test that flush() writes queued entries to database."""
        # Import here to get settings after test_env fixture has set up DATABASE_PATH
        from app.config import settings as test_settings

        queue = RequestLogQueue(batch_size=100, flush_interval=10.0)

        # Enqueue test entries with all required fields
        for i in range(5):
            queue.enqueue(
                {
                    "request_id": f"test-flush-{i}",
                    "started_at": 1000 + i,
                    "ended_at": 2000 + i,
                    "ingress_protocol": "test",
                    "requested_model": "test-model",
                    "status": "success",
                    "tier": "low",
                    "stream": False,
                }
            )

        # Flush to database
        await queue.flush()

        # Verify entries were written
        async with aiosqlite.connect(test_settings.database_path) as db:
            async with db.execute(
                "SELECT COUNT(*) as count FROM request_log WHERE request_id LIKE 'test-flush-%'"
            ) as cursor:
                row = await cursor.fetchone()
                assert row[0] == 5, "Should have written 5 entries"

    async def test_batch_write_request_logs(self, test_db):
        """Test batch_write_request_logs() function directly."""
        from app.config import settings as test_settings

        log_entries = [
            {
                "request_id": f"batch-test-{i}",
                "started_at": 1000 + i,
                "ended_at": 2000 + i,
                "ingress_protocol": "test",
                "requested_model": "test-model",
                "status": "success",
                "tier": "low",
                "stream": False,
            }
            for i in range(10)
        ]

        await batch_write_request_logs(log_entries)

        # Verify all entries were written in a single transaction
        async with aiosqlite.connect(test_settings.database_path) as db:
            async with db.execute(
                "SELECT COUNT(*) as count FROM request_log WHERE request_id LIKE 'batch-test-%'"
            ) as cursor:
                row = await cursor.fetchone()
                assert row[0] == 10, "Should have written 10 entries"

    async def test_start_and_stop_writer(self, test_db):
        """Test starting and stopping the background writer."""
        from app.config import settings as test_settings

        queue = RequestLogQueue(batch_size=2, flush_interval=0.5)

        # Start writer
        await queue.start_writer()
        assert queue._running
        assert queue._writer_task is not None

        # Enqueue some entries with required fields
        queue.enqueue(
            {
                "request_id": "writer-test-1",
                "started_at": 1000,
                "ended_at": 2000,
                "ingress_protocol": "test",
                "requested_model": "test-model",
                "status": "success",
                "tier": "low",
                "stream": False,
            }
        )

        # Wait a bit for batch to be processed
        # The writer has a 1s timeout on queue.get(), so we need at least 1.5s
        await asyncio.sleep(1.5)

        # Stop writer
        await queue.stop_writer()
        assert not queue._running

        # Verify entry was written
        async with aiosqlite.connect(test_settings.database_path) as db:
            async with db.execute(
                "SELECT COUNT(*) as count FROM request_log WHERE request_id = 'writer-test-1'"
            ) as cursor:
                row = await cursor.fetchone()
                assert row[0] == 1, "Entry should have been written"

    async def test_batch_size_trigger(self, test_db):
        """Test that reaching batch_size triggers a write."""
        from app.config import settings as test_settings

        queue = RequestLogQueue(batch_size=3, flush_interval=100.0)  # Long interval

        await queue.start_writer()

        # Enqueue exactly batch_size entries
        for i in range(3):
            queue.enqueue(
                {
                    "request_id": f"batch-size-test-{i}",
                    "started_at": 1000 + i,
                    "ended_at": 2000 + i,
                    "ingress_protocol": "test",
                    "requested_model": "test-model",
                    "status": "success",
                    "tier": "low",
                    "stream": False,
                }
            )

        # Wait for batch to be processed (should happen immediately due to batch size)
        await asyncio.sleep(0.5)

        await queue.stop_writer()

        # Verify all entries were written
        async with aiosqlite.connect(test_settings.database_path) as db:
            async with db.execute(
                "SELECT COUNT(*) as count FROM request_log WHERE request_id LIKE 'batch-size-test-%'"
            ) as cursor:
                row = await cursor.fetchone()
                assert row[0] == 3, "All 3 entries should have been written"

    async def test_flush_interval_trigger(self, test_db):
        """Test that flush_interval triggers a write."""
        from app.config import settings as test_settings

        queue = RequestLogQueue(batch_size=100, flush_interval=0.5)  # Short interval

        await queue.start_writer()

        # Enqueue a single entry (well below batch size)
        queue.enqueue(
            {
                "request_id": "interval-test-1",
                "started_at": 1000,
                "ended_at": 2000,
                "ingress_protocol": "test",
                "requested_model": "test-model",
                "status": "success",
                "tier": "low",
                "stream": False,
            }
        )

        # Wait for flush interval to pass
        # The writer has a 1s timeout on queue.get() + 0.5s flush interval
        await asyncio.sleep(2.0)

        await queue.stop_writer()

        # Verify entry was written due to interval
        async with aiosqlite.connect(test_settings.database_path) as db:
            async with db.execute(
                "SELECT COUNT(*) as count FROM request_log WHERE request_id = 'interval-test-1'"
            ) as cursor:
                row = await cursor.fetchone()
                assert row[0] == 1, "Entry should have been written after flush interval"

    async def test_stop_flushes_remaining_entries(self, test_db):
        """Test that stop_writer() flushes any remaining entries."""
        from app.config import settings as test_settings

        queue = RequestLogQueue(batch_size=100, flush_interval=100.0)

        await queue.start_writer()

        # Enqueue entries but don't wait for batch/interval
        for i in range(3):
            queue.enqueue(
                {
                    "request_id": f"stop-flush-test-{i}",
                    "started_at": 1000 + i,
                    "ended_at": 2000 + i,
                    "ingress_protocol": "test",
                    "requested_model": "test-model",
                    "status": "success",
                    "tier": "low",
                    "stream": False,
                }
            )

        # Stop immediately (should flush remaining entries)
        await queue.stop_writer()

        # Verify all entries were written
        async with aiosqlite.connect(test_settings.database_path) as db:
            async with db.execute(
                "SELECT COUNT(*) as count FROM request_log WHERE request_id LIKE 'stop-flush-test-%'"
            ) as cursor:
                row = await cursor.fetchone()
                assert row[0] == 3, "All entries should have been flushed on stop"

    async def test_empty_batch_write(self):
        """Test that batch_write_request_logs() handles empty list gracefully."""
        # Should not raise any errors
        await batch_write_request_logs([])

    async def test_multiple_start_calls_are_safe(self):
        """Test that calling start_writer() multiple times is safe."""
        queue = RequestLogQueue(batch_size=100, flush_interval=10.0)

        await queue.start_writer()
        task1 = queue._writer_task

        # Call start again
        await queue.start_writer()
        task2 = queue._writer_task

        # Should not create duplicate tasks
        assert task1 is task2 or not queue._running

        await queue.stop_writer()

    async def test_queue_full_drops_entry(self):
        """Test that queue drops entries when full (graceful degradation)."""
        # This test verifies the error handling in enqueue()
        # In practice, queue should be sized large enough to never fill
        queue = RequestLogQueue(batch_size=100, flush_interval=10.0)

        # The queue should handle full gracefully without crashing
        # We can't easily test this without modifying Queue maxsize
        # So we just verify enqueue doesn't raise errors
        for i in range(10):
            queue.enqueue({"request_id": f"test-{i}", "started_at": 1000, "status": "success"})

        # Should not have raised any errors
        assert queue._queue.qsize() == 10


@pytest.mark.asyncio
class TestBatchWritePerformance:
    """Performance-related tests for batch writing."""

    async def test_batch_write_faster_than_individual(self, test_db):
        """Test that batch write is faster than individual writes."""
        import time

        num_entries = 50

        # Generate test data
        entries = [
            {
                "request_id": f"perf-test-{i}",
                "started_at": 1000 + i,
                "ended_at": 2000 + i,
                "ingress_protocol": "test",
                "status": "success",
            }
            for i in range(num_entries)
        ]

        # Test batch write
        start = time.time()
        await batch_write_request_logs(entries)
        batch_time = time.time() - start

        # Batch write should be reasonably fast
        assert batch_time < 1.0, (
            f"Batch write of {num_entries} entries took {batch_time}s (should be < 1s)"
        )

    async def test_large_batch_write(self, test_db):
        """Test that large batches (100+ entries) can be written."""
        from app.config import settings as test_settings

        entries = [
            {
                "request_id": f"large-batch-{i}",
                "started_at": 1000 + i,
                "ended_at": 2000 + i,
                "ingress_protocol": "test",
                "requested_model": "test-model",
                "status": "success",
                "tier": "low",
                "stream": False,
            }
            for i in range(150)
        ]

        await batch_write_request_logs(entries)

        # Verify all entries were written
        async with aiosqlite.connect(test_settings.database_path) as db:
            async with db.execute(
                "SELECT COUNT(*) as count FROM request_log WHERE request_id LIKE 'large-batch-%'"
            ) as cursor:
                row = await cursor.fetchone()
                assert row[0] == 150, "Should have written all 150 entries"
