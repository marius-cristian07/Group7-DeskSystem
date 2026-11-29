#include "../warning_protocol.h"
#include <cassert>

int main() {
    WarningProtocol warning;
    const std::string a(32, 'a'), b(32, 'b');
    bool latch = false, pin = false, on = false, pressAtFinish = false;
    auto command = [&](const std::string &line, uint64_t now) {
        return warning.command(line, now, [&]{ latch = false; }, [&]{ return latch || pin; },
                               [&](bool value){ on = value; if (!value && pressAtFinish) latch = true; });
    };
    assert(command("STOP", 0) == "IDLE");
    assert(command("START " + a, 0) == "ACTIVE " + a && on);
    assert(command("FINISH " + b, 10) == "UNKNOWN " + b);
    latch = true;
    assert(!warning.signal(11, latch));
    assert(command("FINISH " + a, 12) == "CANCEL " + a);
    assert(command("STOP", 13) == "IDLE");
    assert(command("START " + b, 20) == "ACTIVE " + b);
    assert(command("POLL " + b, 2020) == "CANCEL " + b);
    assert(command("STOP", 2030) == "IDLE");
    assert(command("START " + a, 2100) == "ACTIVE " + a);
    pressAtFinish = true;
    assert(command("FINISH " + a, 2101) == "CANCEL " + a);
    pressAtFinish = false;
    assert(command("STOP", 2110) == "IDLE");
    assert(command("START " + b, 2120) == "ACTIVE " + b);
    assert(command("FINISH " + b, 2130) == "CLEAR " + b && !on);
}
