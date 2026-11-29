#pragma once

#include <cstdint>
#include <string>

// One USB warning owns the board until STOP. Time is monotonic milliseconds.
class WarningProtocol {
    std::string owner;
    bool active = false;
    bool cancelled = false;
    uint64_t started = 0, lastContact = 0;

public:
    bool signal(uint64_t now, bool pressed) {
        if (active && (pressed || now - lastContact >= 2000)) {
            active = false;
            cancelled = true;
        }
        return active && ((now - started) / 250) % 2 == 0;
    }

    template<class ResetLatch, class SampleButton, class SetSignal>
    std::string command(const std::string &line, uint64_t now,
                        ResetLatch resetLatch, SampleButton pressed, SetSignal setSignal) {
        if (line == "STOP") {
            active = cancelled = false;
            owner.clear();
            setSignal(false);
            return "IDLE";
        }
        const auto space = line.find(' ');
        if (space == std::string::npos) return {};
        const auto verb = line.substr(0, space);
        const auto id = line.substr(space + 1);
        if (id.size() != 32) return {};
        if (verb == "START" && owner.empty()) {
            resetLatch();
            owner = id;
            started = lastContact = now;
            cancelled = false;
            active = true;
        }
        if (id != owner) return "UNKNOWN " + id;
        setSignal(signal(now, pressed()));
        lastContact = now;
        if (cancelled || pressed()) {
            cancelled = true;
            active = false;
            setSignal(false);
            return "CANCEL " + id;
        }
        if (active && verb == "FINISH") {
            active = false;
            setSignal(false);
            cancelled = pressed();  // final physical sample after disabling outputs
            return (cancelled ? "CANCEL " : "CLEAR ") + id;
        }
        if (active && (verb == "POLL" || verb == "START")) return "ACTIVE " + id;
        return "UNKNOWN " + id;
    }
};
