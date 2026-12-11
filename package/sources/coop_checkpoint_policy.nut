/* Chapter restart policy. Kept separate from game adapters for deterministic tests. */
::coop_cp_policy <- {
    limit = 3,
    target = function(committedCount, hasCheckpoint, hasOpening) {
        if (committedCount >= 3 && hasOpening) return "opening";
        if (committedCount < 3 && hasCheckpoint) return "checkpoint";
        return "native";
    },
    commit = function(previous, kind, applied) {
        if (!applied) return previous;
        if (kind == "checkpoint" && previous < 3) return previous + 1;
        if (kind == "opening") return 0;
        return previous;
    },
    notice = function(kind, committedCount) {
        if (kind == "opening") return "已返回本章起始安全屋，检查点重开次数已重置。";
        if (kind != "checkpoint") return null;
        local line = format("本章检查点重开：%d/3", committedCount);
        if (committedCount == 3) line += "。下次团灭将返回本章起始安全屋。";
        return line;
    }
};
