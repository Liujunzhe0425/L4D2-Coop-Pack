"""Independent, icon-free instructor-style caption controls for weapon skills."""

NOTICE_STEPS = (26, 51, 77, 102, 128, 153, 179, 204, 230, 255)


def skill_notice_controls(control):
    blocks = []
    for index, alpha in enumerate(NOTICE_STEPS):
        spec = {
            "ControlName": "Label", "xpos": "0", "ypos": "0", "wide": "380", "tall": "22",
            "font": "InstructorTitle_ss", "labelText": "", "textAlignment": "center",
            "fgcolor_override": f"255 255 255 {alpha}", "bgcolor_override": "0 0 0 0",
            "paintbackground": "0", "paintborder": "0",
        }
        blocks.append(control(f"CoopSkillNotice{index}", spec, 27000 + index))
    return ("\n" + "\n".join(blocks) + "\n").encode("ascii")
