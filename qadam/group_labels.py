"""Repair only the exact wrapper accidentally saved by the former group form."""
from html import unescape


def clean_group_label(value):
    if not isinstance(value,str):return value
    opening='<span data-no-i18n>'
    closing='</span>'
    for _ in range(10):
        candidate=value.strip()
        if not (candidate.startswith(opening) and candidate.endswith(closing)):
            break
        value=unescape(candidate[len(opening):-len(closing)]).strip()
    return value
