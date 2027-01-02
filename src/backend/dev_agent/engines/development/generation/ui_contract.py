"""Approved procedure labels shared by generation and independent QA."""
import re

_ROLES = {"필드": "field", "드롭다운": "combobox", "콤보박스": "combobox", "입력란": "field", "입력창": "field", "버튼": "button", "탭": "tab", "링크": "link"}
_NAMED = re.compile(r"""['"‘“]([^'"‘’“”\r\n]{1,80})['"’”]\s*(입력란|입력창|필드|드롭다운|콤보박스|버튼|탭|링크)""")


def control_names(content):
    result = {}
    for requirement in content.get("requirements", []):
        for scenario in requirement.get("scenarios", []):
            for step in scenario.get("steps", []):
                for name, role in _NAMED.findall(step):
                    labels = result.setdefault(_ROLES[role], [])
                    if name.strip() and name.strip() not in labels:
                        labels.append(name.strip())
    return result


def required_actions(step):
    """Bind only explicitly named actions, excluding display-only references."""
    for match in _NAMED.finditer(step):
        label, role = match.groups()
        tail = step[match.end():]
        if role in ("버튼", "탭", "링크") and re.match(r"(?:을|를)?\s*(?:클릭|누른다|누릅니다|선택한다)", tail):
            yield "click", label.strip()
        if _ROLES[role] == "combobox" and re.match(r"에서?[^,.]{0,60}선택(?:한다|합니다)", tail):
            yield "select", label.strip()
        if _ROLES[role] == "field" and re.match(r"에[^,.]{0,60}입력(?:한다|합니다)", tail):
            yield "fill", label.strip()
