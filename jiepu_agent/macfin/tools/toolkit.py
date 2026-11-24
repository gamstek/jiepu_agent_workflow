import time
import subprocess


def get_time() -> str:
    """Get current system time in format "YYYY-MM-DD HH:MM:SS"."""
    return time.strftime("%Y-%m-%d %H:%M:%S")


def calculator(expression: str) -> str:
    """Evaluate a math expression and return the result as a string."""
    try:
        return str(eval(expression))
    except Exception as e:
        return f"Error: {e}"


def run_shell(command: str) -> str:
    """Run a shell command and return its output."""
    try:
        result = subprocess.check_output(command, shell=True, text=True)
        return result.strip()
    except subprocess.CalledProcessError as e:
        return f"Shell command error: {e}"


if __name__ == "__main__":
    # Example usage
    print("Current time:", get_time())
    print("Calculation result for '2 + 3 * 4':", calculator("2 + 3 * 4"))
    print("Shell command output for 'echo Hello World':", run_shell("echo Hello World"))
