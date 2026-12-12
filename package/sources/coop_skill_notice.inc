// coop_skill_notice <recipient> <event> <weapon kind/slot> <seconds>
// Independent, box-free, icon-free dynamic caption for the active player's weapon skill.
namespace {
enum SkillEvent { HideActive, ActiveTime, RemainingCooldown, WeaponReady, ChainsawLow, ChainsawEmpty, SentryOccupied, SlideEmpty };
static constexpr int kNoticeLevels = 10;
static constexpr ULONGLONG kNoticeLifetimeMs = 2000;
static constexpr ULONGLONG kNoticeFadeInMs = 180;
static constexpr ULONGLONG kNoticeFadeOutMs = 280;
static constexpr ULONGLONG kNoticeEarlyFadeMs = 220;
static constexpr UINT kNoticeAnimStepMs = 16;

static constexpr const wchar_t *weaponLabels[] = {
    L"Uzi", L"MAC-10", L"MP5", L"木喷", L"铁喷", L"一代连喷", L"二代连喷",
    L"M16", L"AK", L"SCAR", L"SG552", L"猎枪", L"军狙", L"Scout", L"AWP",
    L"M60", L"手枪", L"沙鹰", L"近战武器", L"双持手枪"
};

static SkillEvent noticeEvent = HideActive;
static wchar_t noticeText[64] = {};
static ULONGLONG noticeStartMs;
static ULONGLONG noticeDeadlineMs;
static ULONGLONG noticeFadeOutStartMs;
static bool noticeFadingOut;
static bool noticeNeedsHide;
static int noticeShownLevel = -1;
static VPANEL noticeHandles[kNoticeLevels] = {};
static std::wstring noticeCachedText[kNoticeLevels];

static void HideSkillNoticeCopies(VPANEL panel, int depth = 0) {
    if (!panel || depth > 12) return;
    const char *name = panels->GetName(panel);
    if (name && !strncmp(name, "CoopSkillNotice", 15)) {
        panels->SetVisible(panel, false);
        return;
    }
    for (int i = 0; i < panels->GetChildCount(panel); ++i) {
        HideSkillNoticeCopies(panels->GetChild(panel, i), depth + 1);
    }
}

static void HideAllSkillNotices(VPANEL root) {
    if (!root || !panels) return;
    for (int i = 0; i < kNoticeLevels; ++i) {
        if (noticeHandles[i]) panels->SetVisible(noticeHandles[i], false);
    }
    HideSkillNoticeCopies(root);
    noticeShownLevel = -1;
    noticeNeedsHide = false;
}

static bool CollectSkillNoticeLabels(VPANEL viewport, VPANEL root) {
    char name[32];
    int found = 0;
    for (int i = 0; i < kNoticeLevels; ++i) {
        sprintf_s(name, "CoopSkillNotice%d", i);
        VPANEL p = FindNamed(viewport, name, 1);
        if (!p) p = FindNamed(root, name, 8);
        if (p) {
            if (noticeHandles[i] != p) {
                noticeHandles[i] = p;
                noticeCachedText[i].clear();
            }
            ++found;
        } else {
            noticeHandles[i] = 0;
        }
    }
    return found == kNoticeLevels;
}

static void ScheduleSkillNoticeTimer(ULONGLONG now) {
    if (!timerWindow) return;
    if (noticeEvent == HideActive) {
        KillTimer(timerWindow, 2);
        return;
    }
    UINT delay = kNoticeAnimStepMs;
    if (!noticeFadingOut) {
        const ULONGLONG fadeInEnd = noticeStartMs + kNoticeFadeInMs;
        if (now < fadeInEnd) {
            delay = kNoticeAnimStepMs;
        } else if (now < noticeFadeOutStartMs) {
            const ULONGLONG remain = noticeFadeOutStartMs - now;
            delay = remain > 10000 ? 10000 : static_cast<UINT>(remain);
            if (delay < kNoticeAnimStepMs) delay = kNoticeAnimStepMs;
        } else {
            delay = kNoticeAnimStepMs;
        }
    }
    SetTimer(timerWindow, 2, delay, nullptr);
}

static void StopSkillNotice() {
    if (timerWindow) KillTimer(timerWindow, 2);
    if (noticeEvent != HideActive || noticeShownLevel >= 0) noticeNeedsHide = true;
    noticeEvent = HideActive;
    noticeStartMs = 0;
    noticeDeadlineMs = 0;
    noticeFadeOutStartMs = 0;
    noticeFadingOut = false;
    memset(noticeHandles, 0, sizeof(noticeHandles));
    for (auto &s : noticeCachedText) s.clear();
}

static void RefreshSkillNotice() {
    if (!engine || !engine->IsInGame() || !panels || !view) return;
    auto root = view->GetPanel(PANEL_CLIENTDLL);
    if (!root) return;
    if (noticeEvent == HideActive) {
        if (noticeNeedsHide) HideAllSkillNotices(root);
        return;
    }
    auto team = FindStock(root, 0);
    if (!team) {
        if (timerWindow) SetTimer(timerWindow, 2, 100, nullptr);
        return;
    }
    auto viewport = panels->GetParent(team);
    if (!viewport || !CollectSkillNoticeLabels(viewport, root)) {
        if (timerWindow) SetTimer(timerWindow, 2, 100, nullptr);
        return;
    }
    const ULONGLONG now = GetTickCount64();
    if (now >= noticeDeadlineMs) {
        StopSkillNotice();
        HideAllSkillNotices(root);
        return;
    }
    const bool hudAllowed = (!drawHud || drawHud->GetBool()) && (!hideHud || !(hideHud->GetInt() & 12));
#ifdef COOP_HUD_TOGGLE
    if (!hudAllowed || (noticeEvent==SlideEmpty && (CampaignHud::hidden || CampaignHud::stockHidden))) {
#else
    if (!hudAllowed) {
#endif
        for (int i = 0; i < kNoticeLevels; ++i) panels->SetVisible(noticeHandles[i], false);
        noticeShownLevel = -1;
        ScheduleSkillNoticeTimer(now);
        return;
    }

    // Compute smooth native instructor-style rise/fade-in and gentle fade-out.
    double alpha = 1.0;
    double yShift = 0.0;
    if (noticeFadingOut || now >= noticeFadeOutStartMs) {
        const ULONGLONG fadeSpan = (noticeDeadlineMs > noticeFadeOutStartMs)
            ? (noticeDeadlineMs - noticeFadeOutStartMs) : 1;
        const double u = (now <= noticeFadeOutStartMs) ? 0.0
            : (std::min)(1.0, double(now - noticeFadeOutStartMs) / double(fadeSpan));
        const double ease = u * u;
        alpha = 1.0 - ease;
        yShift = 4.0 * ease;
    } else if (now < noticeStartMs + kNoticeFadeInMs) {
        const double u = (std::min)(1.0, double(now - noticeStartMs) / double(kNoticeFadeInMs));
        const double inv = 1.0 - u;
        const double easeOut = 1.0 - inv * inv * inv;
        alpha = easeOut;
        yShift = 9.0 * (1.0 - easeOut);
    }

    int level = static_cast<int>(alpha * (kNoticeLevels - 1) + 0.5);
    if (level < 0) level = 0;
    if (level >= kNoticeLevels) level = kNoticeLevels - 1;

    int width = 0, height = 0;
    panels->GetSize(viewport, width, height);
    const bool b4b = Parts::B4BActive(root);
    // Lower-center cleanly below the bhop bubble in B4B and stock 1-4; in stock 5-8 sit cleanly above bhop & row 2.
    const int baseY480 = (noticeEvent == SentryOccupied || noticeEvent == SlideEmpty) ? 130 : (b4b ? 424 : (used > 4 ? 278 : 376));
    const int w = (std::min)(width, MulDiv(380, height, 480));
    const int h = MulDiv(22, height, 480);
    const int x = (width - w) / 2;
    const int y = MulDiv(baseY480, height, 480) + static_cast<int>(yShift * double(height) / 480.0 + 0.5);

    VPANEL target = noticeHandles[level];
    if (panels->GetParent(target) != viewport) panels->SetParent(target, viewport);
    panels->SetZPos(target, 27000 + level);
    panels->SetPos(target, x, y);
    panels->SetSize(target, w, h);
    if (noticeCachedText[level] != noticeText) {
        auto *message = new KeyValues("SetText");
        message->SetWString("text", noticeText);
        panels->SendMessage(target, message, 0);
        message->deleteThis();
        noticeCachedText[level] = noticeText;
    }
    // Show the new alpha step before hiding the previous step to eliminate any 1-frame flicker.
    panels->SetVisible(target, true);
    for (int i = 0; i < kNoticeLevels; ++i) {
        if (i != level) panels->SetVisible(noticeHandles[i], false);
    }
    noticeShownLevel = level;
    ScheduleSkillNoticeTimer(now);
}

static void ExpireSkillNotice() {
    if (noticeEvent == HideActive) {
        if (timerWindow) KillTimer(timerWindow, 2);
        return;
    }
    RefreshSkillNotice();
}

static void ReceiveSkillNotice(const CCommand &args) {
    if (!engine || !engine->IsInGame() || !timerWindow || args.ArgC() != 5) return;
    int recipient, type, detail, seconds;
    const char *field = args[1];
    if (!ReadInt(field, 1, 64, 0, recipient) || recipient != engine->GetLocalPlayer()) return;
    field = args[2]; if (!ReadInt(field, HideActive, SlideEmpty, 0, type)) return;
    field = args[3]; if (!ReadInt(field, 0, 19, 0, detail)) return;
    field = args[4]; if (!ReadInt(field, 0, 45, 0, seconds)) return;

    const ULONGLONG now = GetTickCount64();
    // A denied deployment gets its full native two-second notice.
    // Active skill remaining-time broadcasts can resume after it expires.
    if ((noticeEvent == SentryOccupied || noticeEvent == SlideEmpty) && now < noticeDeadlineMs && type < SentryOccupied) return;
    switch (type) {
        case HideActive:
            if (noticeEvent == ActiveTime && !detail && !seconds) {
                if (!noticeFadingOut) {
                    noticeFadingOut = true;
                    noticeFadeOutStartMs = now;
                    noticeDeadlineMs = now + kNoticeEarlyFadeMs;
                    RefreshSkillNotice();
                }
            }
            return;
        case ActiveTime:
            if (seconds < 1 || seconds > 8) return;
            swprintf_s(noticeText, L"%ls狂热 | 剩余 %d 秒", weaponLabels[detail], seconds);
            break;
        case RemainingCooldown:
            if (detail > 1 || !seconds) return;
            swprintf_s(noticeText, L"%ls狂热冷却 | 还剩 %d 秒", detail ? L"近战" : L"枪械", seconds);
            break;
        case ChainsawLow:
            if (detail || seconds < 1 || seconds > 24) return;
            swprintf_s(noticeText, L"电锯油量不足 5%% | 还需约 %d 秒启动", seconds);
            break;
        case ChainsawEmpty:
            if (detail || seconds) return;
            wcscpy_s(noticeText, L"电锯油量已耗尽 | 正在自动补油");
            break;
        case SentryOccupied:
            if (detail > 1 || seconds) return;
            wcscpy_s(noticeText, detail ? L"队伍已部署迷你炮台" : L"队伍已部署普通炮台");
            break;
        case SlideEmpty:
            if (detail || seconds) return;
            wcscpy_s(noticeText, L"滑铲的充能点不足");
            break;
        case WeaponReady:
            if (detail > 1 || seconds) return;
            swprintf_s(noticeText, L"%ls武器狂热已就绪", detail ? L"副" : L"主");
            break;
    }

    const auto nextEvent = static_cast<SkillEvent>(type);
    const bool continueActive = (nextEvent == ActiveTime && noticeEvent == ActiveTime && !noticeFadingOut && now < noticeFadeOutStartMs);
    noticeEvent = nextEvent;
    noticeFadingOut = false;
    if (!continueActive) noticeStartMs = now;
    noticeDeadlineMs = now + (nextEvent == SlideEmpty ? 1000 : kNoticeLifetimeMs);
    noticeFadeOutStartMs = noticeDeadlineMs - kNoticeFadeOutMs;
    RefreshSkillNotice();
}

static ConCommand skillNotice("coop_skill_notice", ReceiveSkillNotice,
    "Display this survivor's weapon skill notification.", FCVAR_SERVER_CAN_EXECUTE);
}
