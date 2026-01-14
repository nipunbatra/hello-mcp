"""Simple FastMCP Calculator Server - Single source of truth"""
from fastmcp import FastMCP
import math

mcp = FastMCP("Calculator")


# ============ CORE MATH FUNCTIONS (used by both tools and evaluate) ============

def _to_num(val) -> float:
    """Convert value to number - handles strings with expressions"""
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        try:
            return float(eval(val, {"__builtins__": {}}, MATH_FUNCTIONS))
        except:
            return float(val)
    return float(val)


def _add(a, b) -> float:
    return _to_num(a) + _to_num(b)


def _subtract(a, b) -> float:
    return _to_num(a) - _to_num(b)


def _multiply(a, b) -> float:
    return _to_num(a) * _to_num(b)


def _divide(a, b) -> float:
    b_val = _to_num(b)
    if b_val == 0:
        raise ValueError("Cannot divide by zero")
    return _to_num(a) / b_val


def _factorial(n) -> int:
    return math.factorial(int(_to_num(n)))


def _power(base, exp) -> float:
    return _to_num(base) ** _to_num(exp)


def _sqrt(n) -> float:
    return math.sqrt(_to_num(n))


def _modulo(a, b) -> int:
    return int(_to_num(a)) % int(_to_num(b))


def _fibonacci(n) -> int:
    n = int(_to_num(n))
    if n < 0:
        raise ValueError("n must be non-negative")
    if n <= 1:
        return n
    a, b = 0, 1
    for _ in range(2, n + 1):
        a, b = b, a + b
    return b


def _fibonacci_sum(n) -> int:
    n = int(_to_num(n))
    if n <= 0:
        return 0
    total, a, b = 0, 0, 1
    for _ in range(n):
        total += a
        a, b = b, a + b
    return total


def _is_greater(a, b) -> bool:
    return _to_num(a) > _to_num(b)


def _is_prime(n) -> bool:
    n = int(_to_num(n))
    if n < 2:
        return False
    for i in range(2, int(n**0.5) + 1):
        if n % i == 0:
            return False
    return True


def _nth_prime(n) -> int:
    """Get the nth prime (1-indexed: nth_prime(1)=2, nth_prime(2)=3, ...)"""
    n = int(_to_num(n))
    count, num = 0, 1
    while count < n:
        num += 1
        if _is_prime(num):
            count += 1
    return num


def _prime_sum(n) -> int:
    """Sum of first n primes"""
    n = int(_to_num(n))
    total, count, num = 0, 0, 1
    while count < n:
        num += 1
        if _is_prime(num):
            total += num
            count += 1
    return total


# ============ MATH FUNCTIONS REGISTRY ============

MATH_FUNCTIONS = {
    # Basic operations
    "add": _add, "subtract": _subtract, "multiply": _multiply, "divide": _divide,
    # Advanced math
    "factorial": _factorial, "power": _power, "sqrt": _sqrt, "modulo": _modulo,
    # Sequences
    "fibonacci": _fibonacci, "fib": _fibonacci,
    "fibonacci_sum": _fibonacci_sum, "fib_sum": _fibonacci_sum,
    # Comparisons
    "is_greater": _is_greater, "gt": _is_greater,
    # Primes
    "is_prime": _is_prime, "nth_prime": _nth_prime, "prime_sum": _prime_sum,
    # Python builtins (safe subset)
    "abs": abs, "pow": pow, "round": round, "min": min, "max": max,
    "sum": sum, "range": range, "len": len, "int": int, "float": float,
    "list": list, "tuple": tuple, "sorted": sorted, "reversed": reversed,
    "all": all, "any": any, "zip": zip, "map": map, "filter": filter,
    "True": True, "False": False,
    # Math module
    "pi": math.pi, "e": math.e,
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "log": math.log, "log10": math.log10, "exp": math.exp,
    "ceil": math.ceil, "floor": math.floor,
}


# ============ MCP TOOLS (thin wrappers) ============

@mcp.tool()
def add(a, b) -> float:
    """Add two numbers"""
    return _add(a, b)


@mcp.tool()
def subtract(a, b) -> float:
    """Subtract b from a"""
    return _subtract(a, b)


@mcp.tool()
def multiply(a, b) -> float:
    """Multiply two numbers"""
    return _multiply(a, b)


@mcp.tool()
def divide(a, b) -> float:
    """Divide a by b"""
    return _divide(a, b)


@mcp.tool()
def evaluate(expression: str) -> float:
    """Evaluate a math expression. ONLY these functions are available:
    Math: add, subtract, multiply, divide, factorial, power, sqrt, modulo
    Sequences: fibonacci, fib, fibonacci_sum, fib_sum
    Primes: is_prime, nth_prime, prime_sum
    Trig: sin, cos, tan, log, log10, exp, ceil, floor
    Python: sum, range, len, min, max, abs, round, pow, int, float
    Constants: pi, e

    Examples: 'factorial(5) * 2', 'prime_sum(10)', 'sum(fibonacci(i) for i in range(10))'"""
    try:
        # Pass MATH_FUNCTIONS as globals so generator expressions can access them
        safe_globals = {"__builtins__": {}}
        safe_globals.update(MATH_FUNCTIONS)
        return float(eval(expression, safe_globals))
    except Exception as ex:
        raise ValueError(f"Could not evaluate '{expression}': {ex}")


@mcp.tool()
def factorial(n: int) -> int:
    """Calculate factorial of n (n!). Example: factorial(5) = 120"""
    return _factorial(n)


@mcp.tool()
def power(base: float, exponent: float) -> float:
    """Calculate base^exponent. Example: power(2, 10) = 1024"""
    return _power(base, exponent)


@mcp.tool()
def sqrt(n: float) -> float:
    """Calculate square root. Example: sqrt(144) = 12"""
    return _sqrt(n)


@mcp.tool()
def modulo(a: int, b: int) -> int:
    """Get remainder of a/b. Example: modulo(17, 5) = 2"""
    return _modulo(a, b)


@mcp.tool()
def is_greater(a: float, b: float) -> bool:
    """Check if a > b. Returns true or false."""
    return _is_greater(a, b)


@mcp.tool()
def is_prime(n: int) -> bool:
    """Check if n is prime. Example: is_prime(17) = True"""
    return _is_prime(n)


@mcp.tool()
def nth_prime(n: int) -> int:
    """Get the nth prime number (1-indexed). Example: nth_prime(5) = 11"""
    return _nth_prime(n)


@mcp.tool()
def prime_sum(n: int) -> int:
    """Sum of first n prime numbers. Example: prime_sum(5) = 28 (2+3+5+7+11)"""
    return _prime_sum(n)


@mcp.tool()
def fibonacci(n: int) -> int:
    """Get nth Fibonacci number (0-indexed). Example: fibonacci(10) = 55"""
    return _fibonacci(n)


@mcp.tool()
def fibonacci_sum(n: int) -> int:
    """Sum of first n Fibonacci numbers. Example: fibonacci_sum(10) = 88"""
    return _fibonacci_sum(n)


if __name__ == "__main__":
    mcp.run()
