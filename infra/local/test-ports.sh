# Revenue OS: the fixed ports of the test stacks, in one place (SR-131). Sourced, never run.
#
# Linux takes the local port of every outgoing connection from 32768 to 60999. A stack whose fixed port lies there
# sometimes cannot start: "address already in use", although nobody listens. So every fixed port lies in 25000 to 29999,
# and a random one is drawn from RANDOM_PORTS: above the usual services, below Kubernetes' 30000 and that range.
# tests/ci/check_ports.py (`make scan-source`) checks this file, and that no other file brings such a port back.

# The developer's own stack (docker-compose.yml, .env). These numbers stay: changing them is the developer's choice.
LOCAL_STACK_PORTS=(55432 57233 58233 8000 8001)

GATE_PG_PORT=25433         # also written in docker-compose.gate.yml and .env.example, which cannot read this file
GATE_TEMPORAL_PORT=27234   # also written in docker-compose.gate.yml
GATE_API_PORT=28100
# The gate port until SR-131. An .env copied from the example of that time names it; run-with-env.sh then takes the new one.
OLD_GATE_PG_PORT=55433

FI_PG_PORT=25441
FI_API_PORT=28101
FI_FAULTY_PORT=28102
FI_S03_PG_PORT=25442       # part s03 of `make gate-fi`, beside part base on one machine
FI_S03_API_PORT=28103
FI_S03_FAULTY_PORT=28104
FI_S04_PG_PORT=25443       # part s04
FI_S04_API_PORT=28105
FI_S04_FAULTY_PORT=28106

SHARED_STACK_PORTS=("${LOCAL_STACK_PORTS[@]}" "$GATE_PG_PORT" "$GATE_TEMPORAL_PORT" "$GATE_API_PORT")
FI_STACK_PORTS=("$FI_PG_PORT" "$FI_API_PORT" "$FI_FAULTY_PORT" "$FI_S03_PG_PORT" "$FI_S03_API_PORT" "$FI_S03_FAULTY_PORT"
                "$FI_S04_PG_PORT" "$FI_S04_API_PORT" "$FI_S04_FAULTY_PORT")

RANDOM_PORTS=(20000 24999)

TEST_PORTS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
free_test_port() { # prints a free loopback port of RANDOM_PORTS; $@ = ports that it must not be
  python3 -I "$TEST_PORTS_DIR/free_test_port.py" "$@"
}
