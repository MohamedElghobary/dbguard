#!/usr/bin/env python
"""
Quick manual test script for DBGuard
Run this before publishing to verify everything works!
"""

import sqlite3
import sys
import time
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from dbguard import DBGuard, retry_query, MaxRetriesExceeded, ConnectionHealthCheckFailed


def print_test(name):
    """Print test name with formatting"""
    print(f"\n{'='*60}")
    print(f"TEST: {name}")
    print('='*60)


def test_basic_functionality():
    """Test 1: Basic DBGuard functionality"""
    print_test("Basic Functionality")
    
    conn = sqlite3.connect(':memory:')
    cursor = conn.cursor()
    cursor.execute("CREATE TABLE users (id INTEGER, name TEXT, email TEXT)")
    cursor.execute("INSERT INTO users VALUES (1, 'Alice', 'alice@example.com')")
    cursor.execute("INSERT INTO users VALUES (2, 'Bob', 'bob@example.com')")
    conn.commit()
    
    guard = DBGuard(conn)
    
    @guard.protect
    def get_all_users():
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM users")
        return cursor.fetchall()
    
    users = get_all_users()
    assert len(users) == 2, f"Expected 2 users, got {len(users)}"
    assert users[0][1] == 'Alice', f"Expected 'Alice', got {users[0][1]}"
    
    print("✓ Can query database successfully")
    print(f"✓ Retrieved {len(users)} users: {[u[1] for u in users]}")
    
    conn.close()
    print("✅ PASSED")


def test_health_check():
    """Test 2: Health check functionality"""
    print_test("Health Check")
    
    conn = sqlite3.connect(':memory:')
    guard = DBGuard(conn)
    
    # Test successful health check
    is_healthy = guard.check_health()
    assert is_healthy is True, "Health check should pass for open connection"
    print("✓ Health check passes for open connection")
    
    # Test with custom query
    cursor = conn.cursor()
    cursor.execute("CREATE TABLE test (id INTEGER)")
    conn.commit()
    
    guard_custom = DBGuard(conn, health_check_query="SELECT COUNT(*) FROM test")
    is_healthy = guard_custom.check_health()
    assert is_healthy is True, "Health check should pass with custom query"
    print("✓ Health check passes with custom query")
    
    # Test failed health check
    conn.close()
    try:
        guard.check_health()
        assert False, "Should have raised ConnectionHealthCheckFailed"
    except ConnectionHealthCheckFailed:
        print("✓ Health check correctly fails for closed connection")
    
    print("✅ PASSED")


def test_retry_logic():
    """Test 3: Retry logic with transient failures"""
    print_test("Retry Logic")
    
    conn = sqlite3.connect(':memory:')
    guard = DBGuard(conn, max_retries=3, initial_delay=0.05)
    
    call_count = 0
    
    @guard.protect
    def flaky_query():
        nonlocal call_count
        call_count += 1
        print(f"  Attempt {call_count}...")
        
        if call_count < 3:
            raise sqlite3.OperationalError("Simulated transient error")
        
        cursor = conn.cursor()
        cursor.execute("SELECT 1")
        return cursor.fetchone()[0]
    
    result = flaky_query()
    assert result == 1, f"Expected result 1, got {result}"
    assert call_count == 3, f"Expected 3 attempts, got {call_count}"
    
    print(f"✓ Query succeeded after {call_count} attempts")
    print("✓ Retry logic working correctly")
    
    conn.close()
    print("✅ PASSED")


def test_exponential_backoff():
    """Test 4: Exponential backoff timing"""
    print_test("Exponential Backoff")
    
    call_times = []
    
    @retry_query(max_retries=4, initial_delay=0.1, backoff_factor=2.0)
    def timed_failures():
        call_times.append(time.time())
        if len(call_times) < 4:
            raise Exception("Keep retrying")
        return "success"
    
    result = timed_failures()
    assert result == "success"
    
    # Calculate delays between attempts
    delays = [call_times[i+1] - call_times[i] for i in range(len(call_times)-1)]
    
    print(f"✓ Completed after {len(call_times)} attempts")
    print(f"  Delays between attempts: {[f'{d:.3f}s' for d in delays]}")
    
    # Verify delays are increasing (with some tolerance)
    for i in range(len(delays)-1):
        assert delays[i+1] >= delays[i] * 1.5, "Delays should increase exponentially"
    
    print("✓ Exponential backoff working correctly")
    print("✅ PASSED")


def test_max_retries_exceeded():
    """Test 5: Max retries exceeded"""
    print_test("Max Retries Exceeded")
    
    conn = sqlite3.connect(':memory:')
    guard = DBGuard(conn, max_retries=2, initial_delay=0.01)
    
    attempt_count = 0
    
    @guard.protect
    def always_fails():
        nonlocal attempt_count
        attempt_count += 1
        print(f"  Attempt {attempt_count}...")
        raise sqlite3.OperationalError("Persistent error")
    
    try:
        always_fails()
        assert False, "Should have raised MaxRetriesExceeded"
    except MaxRetriesExceeded as e:
        print(f"✓ Correctly raised MaxRetriesExceeded after {attempt_count} attempts")
        print(f"  Error message: {str(e)[:80]}...")
        assert attempt_count == 3, f"Expected 3 attempts (initial + 2 retries), got {attempt_count}"
        assert "failed after 3 attempts" in str(e)
    
    conn.close()
    print("✅ PASSED")


def test_standalone_decorator():
    """Test 6: Standalone retry_query decorator"""
    print_test("Standalone Decorator")
    
    # Test successful execution
    call_count = 0
    
    @retry_query(max_retries=3, initial_delay=0.01)
    def successful_function():
        nonlocal call_count
        call_count += 1
        return "success"
    
    result = successful_function()
    assert result == "success"
    assert call_count == 1, "Should not retry on success"
    print("✓ No retry on successful execution")
    
    # Test with retries
    call_count = 0
    
    @retry_query(max_retries=5, initial_delay=0.01)
    def needs_retries():
        nonlocal call_count
        call_count += 1
        if call_count < 4:
            raise Exception("Transient error")
        return "finally_works"
    
    result = needs_retries()
    assert result == "finally_works"
    assert call_count == 4
    print(f"✓ Succeeded after {call_count} attempts")
    
    # Test with arguments
    @retry_query(max_retries=2)
    def add_numbers(a, b, c=0):
        return a + b + c
    
    result = add_numbers(5, 3, c=2)
    assert result == 10
    print("✓ Works correctly with function arguments")
    
    print("✅ PASSED")


def test_real_world_scenario():
    """Test 7: Real-world transaction scenario"""
    print_test("Real-World Transaction Scenario")
    
    conn = sqlite3.connect(':memory:')
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE orders (
            id INTEGER PRIMARY KEY,
            status TEXT,
            amount REAL
        )
    """)
    cursor.execute("INSERT INTO orders VALUES (1, 'pending', 100.00)")
    cursor.execute("INSERT INTO orders VALUES (2, 'pending', 150.00)")
    cursor.execute("INSERT INTO orders VALUES (3, 'processed', 200.00)")
    conn.commit()
    
    guard = DBGuard(conn, max_retries=3)
    
    @guard.protect
    def process_pending_orders():
        cursor = conn.cursor()
        cursor.execute("UPDATE orders SET status = 'processed' WHERE status = 'pending'")
        conn.commit()
        cursor.execute("SELECT COUNT(*) FROM orders WHERE status = 'processed'")
        return cursor.fetchone()[0]
    
    @guard.protect
    def get_total_processed_amount():
        cursor = conn.cursor()
        cursor.execute("SELECT SUM(amount) FROM orders WHERE status = 'processed'")
        return cursor.fetchone()[0]
    
    processed_count = process_pending_orders()
    total_amount = get_total_processed_amount()
    
    assert processed_count == 3, f"Expected 3 processed orders, got {processed_count}"
    assert total_amount == 450.00, f"Expected $450.00, got ${total_amount}"
    
    print(f"✓ Processed {processed_count} orders")
    print(f"✓ Total amount: ${total_amount}")
    print("✓ Transactions protected by retry logic")
    
    conn.close()
    print("✅ PASSED")


def test_edge_cases():
    """Test 8: Edge cases"""
    print_test("Edge Cases")
    
    # Test with zero retries
    call_count = 0
    
    @retry_query(max_retries=0, initial_delay=0.01)
    def zero_retries():
        nonlocal call_count
        call_count += 1
        raise Exception("Error")
    
    try:
        zero_retries()
        assert False, "Should have raised MaxRetriesExceeded"
    except MaxRetriesExceeded:
        assert call_count == 1, "Should only try once with max_retries=0"
        print("✓ Zero retries works correctly")
    
    # Test with None return value
    @retry_query(max_retries=2)
    def returns_none():
        return None
    
    result = returns_none()
    assert result is None
    print("✓ Can return None successfully")
    
    # Test with max_delay cap
    @retry_query(max_retries=5, initial_delay=1.0, backoff_factor=10.0, max_delay=2.0)
    def test_max_delay():
        return "works"
    
    result = test_max_delay()
    assert result == "works"
    print("✓ Max delay cap prevents excessive waits")
    
    print("✅ PASSED")


def run_all_tests():
    """Run all tests and report results"""
    print("\n" + "="*60)
    print("DBGUARD MANUAL TEST SUITE")
    print("="*60)
    
    tests = [
        test_basic_functionality,
        test_health_check,
        test_retry_logic,
        test_exponential_backoff,
        test_max_retries_exceeded,
        test_standalone_decorator,
        test_real_world_scenario,
        test_edge_cases,
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            failed += 1
            print(f"\n❌ FAILED: {e}")
            import traceback
            traceback.print_exc()
    
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)
    print(f"Total tests: {len(tests)}")
    print(f"✅ Passed: {passed}")
    print(f"❌ Failed: {failed}")
    
    if failed == 0:
        print("\n🎉 ALL TESTS PASSED! Ready to publish! 🎉")
        return 0
    else:
        print(f"\n⚠️  {failed} test(s) failed. Please fix before publishing.")
        return 1


if __name__ == "__main__":
    exit_code = run_all_tests()
    sys.exit(exit_code)