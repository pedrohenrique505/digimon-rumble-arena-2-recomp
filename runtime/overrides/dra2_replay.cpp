#include "dra2_replay.h"

#include "ps2_runtime.h"
#include "ps2_runtime_macros.h"
#include "ps2_stubs.h"
#include "ps2_recompiled_functions.h"
#include "runtime/ee_scheduler.h"

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <map>
#include <utility>

namespace
{
    constexpr uint32_t kFrameCounter = 0x00538930u;
    constexpr uint32_t kPadRead = 0x003F2F18u;
    constexpr uint32_t kReadDone = 0x003EA170u;
    constexpr uint32_t kReleased = 0xFFFFFFFFu;

    std::map<std::pair<uint32_t, uint32_t>, std::deque<uint32_t>> g_counts;
    std::map<uint32_t, uint16_t> g_buttons;
    std::deque<std::pair<uint32_t, uint32_t>> g_readsDone; // quadro e último Count lido
    std::deque<GuestInvocation> g_heldReads;
    PS2Runtime *g_runtime = nullptr;
    uint32_t g_lastCount = 0u;

    FILE *openOrDie(const char *path)
    {
        FILE *file = std::fopen(path, "r");
        if (!file)
        {
            std::perror(path);
            std::exit(EXIT_FAILURE);
        }
        return file;
    }

    void releaseDueReads(uint8_t *rdram);

    // Leitura sem par na gravação: o tempo anda 1 ciclo, nunca para trás.
    uint32_t replayCount(uint8_t *rdram, R5900Context *ctx)
    {
        const uint32_t frame = Ps2FastRead32(rdram, kFrameCounter);
        const auto it = g_counts.find({frame, ctx->pc});
        uint32_t value = g_lastCount + 1u;
        if (it != g_counts.end() && !it->second.empty())
        {
            if (static_cast<int32_t>(it->second.front() - g_lastCount) > 0)
                value = it->second.front();
            it->second.pop_front();
        }
        else
        {
            std::fprintf(stderr, "[dra2] Count sem gravação: quadro %u pc 0x%08X\n", frame, ctx->pc);
        }
        g_lastCount = value;
        releaseDueReads(rdram);
        return value;
    }

    void releaseDueReads(uint8_t *rdram)
    {
        const uint32_t frame = Ps2FastRead32(rdram, kFrameCounter);
        while (!g_heldReads.empty() && !g_readsDone.empty())
        {
            const auto [dueFrame, dueCount] = g_readsDone.front();
            if (frame < dueFrame || (frame == dueFrame && static_cast<int32_t>(g_lastCount - dueCount) < 0))
                return;
            g_readsDone.pop_front();
            GuestInvocation invocation = g_heldReads.front();
            g_heldReads.pop_front();
            g_runtime->eeScheduler().queueInvocation(std::move(invocation));
        }
    }

    // 0x003EA170: tratador do SID 0x20, chamado pelo IOP quando uma leitura de disco
    // termina. A entrega espera o quadro em que o oráculo a recebeu.
    void replayReadDone(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        const uint32_t buffer = getRegU32(ctx, 5);
        if (getRegU32(ctx, 4) == kReleased)
        {
            Ps2FastWrite64(rdram, buffer, GPR_U64(ctx, 7));
        }
        else if (g_runtime)
        {
            GuestInvocation held{};
            held.kind = GuestInvocationKind::RpcCallback;
            held.context = *ctx;
            SET_GPR_U32(&held.context, 4, kReleased);
            SET_GPR_U64(&held.context, 7, Ps2FastRead64(rdram, buffer));
            g_heldReads.push_back(std::move(held));
            setReturnU32(ctx, buffer);
            ctx->pc = getRegU32(ctx, 31);
            releaseDueReads(rdram);
            return;
        }
        FUN_003ea170_0x3ea170(rdram, ctx, runtime);
    }

    void replayPadRead(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)
    {
        const bool first = getRegU32(ctx, 4) == 0u && getRegU32(ctx, 5) == 0u;
        uint8_t *data = getMemPtr(rdram, getRegU32(ctx, 6));
        ctx->pc = getRegU32(ctx, 31);
        ps2_stubs::scePadRead(rdram, ctx, runtime);
        if (!first || !data || getRegU32(ctx, 2) == 0u)
            return;

        // No oráculo o aperto feito no quadro N chega ao jogo no N+1.
        const uint32_t frame = Ps2FastRead32(rdram, kFrameCounter);
        const auto next = g_buttons.lower_bound(frame);
        const uint16_t pressed = next == g_buttons.begin() ? 0u : std::prev(next)->second;
        data[2] = static_cast<uint8_t>(~pressed);
        data[3] = static_cast<uint8_t>(~pressed >> 8);
        std::memset(data + 4, 0x80, 4);
    }
}

void dra2_replay::installIfRequested(PS2Runtime &runtime)
{
    if (const char *path = std::getenv("DRA2_COUNT_REPLAY"))
    {
        FILE *file = openOrDie(path);
        uint32_t frame, pc, value;
        while (std::fscanf(file, "%u %x %u", &frame, &pc, &value) == 3)
            g_counts[{frame, pc}].push_back(value);
        std::fclose(file);
        g_ps2CountHook = replayCount;
    }
    if (const char *path = std::getenv("DRA2_DISC_REPLAY"))
    {
        FILE *file = openOrDie(path);
        uint32_t frame, count;
        while (std::fscanf(file, "%u %u", &frame, &count) == 2)
            g_readsDone.emplace_back(frame, count);
        std::fclose(file);
        g_runtime = &runtime;
        runtime.replaceFunction(kReadDone, replayReadDone);
    }
    if (const char *path = std::getenv("DRA2_PAD_FRAMES"))
    {
        FILE *file = openOrDie(path);
        uint32_t frame, pressed;
        while (std::fscanf(file, "%u %x", &frame, &pressed) == 2)
            g_buttons[frame] = static_cast<uint16_t>(pressed);
        std::fclose(file);
        runtime.replaceFunction(kPadRead, replayPadRead);
    }
}
