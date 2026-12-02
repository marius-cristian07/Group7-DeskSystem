#include "pico/stdlib.h"
#include <cstdio>
#include <string>

constexpr uint LED_RED = 7;
constexpr uint BUTTON = 10;
constexpr uint BUZZER = 20;
constexpr unsigned LINK_TIMEOUT_MS = 2000;
constexpr unsigned SNOOZE_HOLD_MS = 1000;

enum class Mode { idle, movement, reminder };
static Mode mode = Mode::idle;
static std::string token;
static absolute_time_t started, lastMessage, pressedAt;
static volatile bool risingEdge;
static bool buttonDown, cancelled, finished;
static const char *reminderResponse = nullptr;

static void output(bool light, bool sound)
{
    gpio_put(LED_RED, light);
    gpio_put(BUZZER, sound);
}

static void reset()
{
    output(false, false);
    mode = Mode::idle;
    token.clear();
    cancelled = finished = false;
    buttonDown = risingEdge = false;
    reminderResponse = nullptr;
}

static void start(Mode requested, const std::string &id)
{
    reset();
    mode = requested;
    token = id;
    started = lastMessage = get_absolute_time();
    // A held button vetoes a movement immediately.
    cancelled = requested == Mode::movement && gpio_get(BUTTON);
}

static void sample()
{
    if (mode == Mode::idle)
        return;

    const auto now = get_absolute_time();
    const auto elapsed = absolute_time_diff_us(started, now) / 1000;
    const bool held = gpio_get(BUTTON);
    if (mode == Mode::movement) {
        if (held || risingEdge || absolute_time_diff_us(lastMessage, now) >= LINK_TIMEOUT_MS * 1000)
            cancelled = true;
        const bool pulse = !finished && !cancelled && (elapsed / 250) % 2 == 0;
        output(pulse, pulse);
        return;
    }
    if (absolute_time_diff_us(lastMessage, now) >= LINK_TIMEOUT_MS * 1000) {
        reset();
        return;
    }
    if (held && !buttonDown) {
        pressedAt = now;
        buttonDown = true;
    } else if (buttonDown && !reminderResponse) {
        const auto duration = absolute_time_diff_us(pressedAt, now) / 1000;
        if (duration >= SNOOZE_HOLD_MS)
            reminderResponse = "SNOOZE";
        else if (!held && duration >= 25)
            reminderResponse = "ACK";
    }
    if (!held)
        buttonDown = false;
    output(!reminderResponse && (elapsed / 750) % 2 == 0, !reminderResponse && elapsed < 120);
}

static void button_rising(uint, uint32_t)
{
    risingEdge = true;
}

static void handle(const std::string &line)
{
    if (line == "STOP") {
        reset();
        puts("IDLE");
        return;
    }
    if (line == "PING") {
        puts(mode == Mode::idle ? "IDLE" : "BUSY");
        return;
    }
    const auto space = line.find(' ');
    if (space == std::string::npos)
        return;
    const auto cmd = line.substr(0, space);
    const auto id = line.substr(space + 1);
    if (id.empty() || id.find(' ') != std::string::npos)
        return;

    if (cmd == "START" && mode != Mode::movement && id.size() == 32)
        start(Mode::movement, id); // Red warning immediately preempts posture feedback.
    if (cmd == "REMIND" && mode == Mode::idle)
        start(Mode::reminder, id);
    if (id != token) {
        printf("UNKNOWN %s\n", id.c_str());
        return;
    }
    sample(); // Check expiry and the physical button before renewing the link.
    lastMessage = get_absolute_time();
    const char *reply = "UNKNOWN";
    if (mode == Mode::movement && (cmd == "START" || cmd == "POLL" || cmd == "FINISH")) {
        if (cancelled || risingEdge || gpio_get(BUTTON)) {
            cancelled = true;
            output(false, false);
            reply = "CANCEL";
        } else if (cmd == "FINISH" && !finished) {
            finished = true;
            output(false, false);
            reply = (risingEdge || gpio_get(BUTTON)) ? "CANCEL" : "CLEAR";
        } else if (!finished) {
            reply = "ACTIVE";
        }
    } else if (mode == Mode::reminder && cmd == "REMIND") {
        reply = reminderResponse ? reminderResponse : "REMINDING";
    }
    printf("%s %s\n", reply, id.c_str());
}

int main()
{
    stdio_init_all();
    for (uint pin : {LED_RED, BUZZER}) {
        gpio_init(pin);
        gpio_set_dir(pin, GPIO_OUT);
    }
    output(false, false);
    gpio_init(BUTTON);
    gpio_set_dir(BUTTON, GPIO_IN);
    gpio_pull_down(BUTTON);
    gpio_set_irq_enabled_with_callback(BUTTON, GPIO_IRQ_EDGE_RISE, true, button_rising);

    std::string line;
    bool overflow = false;
    while (true) {
        sample();
        int ch;
        while ((ch = getchar_timeout_us(0)) >= 0) {
            if (ch == '\n') {
                if (!overflow)
                    handle(line);
                line.clear();
                overflow = false;
            } else if (ch != '\r') {
                if (line.size() < 128)
                    line += static_cast<char>(ch);
                else
                    overflow = true;
            }
        }
        sleep_ms(2);
    }
}
