"""Interview directions ("skills") defined by SKILL.md files under app/skills/<skill_id>/.

Each SKILL.md starts with a YAML front matter block describing the scope (categories and their
weights), the difficulty mix and optionally the stage ratio; the Markdown body is the interviewer
guide that goes into the question prompt.
"""

from functools import lru_cache
from pathlib import Path

import yaml
from fastapi import HTTPException, status
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.modules.interview.stages import STAGE_ORDER, split_by_weight

SKILLS_DIR = Path(__file__).resolve().parents[2] / "skills"
DIFFICULTIES = ("简单", "中等", "困难")


class SkillCategory(BaseModel):
    key: str = Field(min_length=1)
    label: str = Field(min_length=1)
    weight: float = Field(gt=0)


class Skill(BaseModel):
    id: str
    name: str = Field(min_length=1)
    description: str = ""
    target_role: str = Field(min_length=1)
    order: int = 100
    categories: list[SkillCategory] = Field(min_length=1)
    difficulty_mix: dict[str, float] = Field(default_factory=lambda: {"简单": 0.2, "中等": 0.5, "困难": 0.3})
    stage_ratio: dict[str, float] = Field(default_factory=dict)
    guide: str = ""

    @field_validator("difficulty_mix")
    @classmethod
    def check_difficulties(cls, value: dict[str, float]) -> dict[str, float]:
        unknown = set(value) - set(DIFFICULTIES)
        if unknown:
            raise ValueError(f"unknown difficulties: {sorted(unknown)}")
        return value

    @field_validator("stage_ratio")
    @classmethod
    def check_stages(cls, value: dict[str, float]) -> dict[str, float]:
        unknown = set(value) - set(STAGE_ORDER)
        if unknown:
            raise ValueError(f"unknown stages: {sorted(unknown)}")
        return value


def parse_skill_markdown(skill_id: str, text: str) -> Skill:
    if not text.startswith("---"):
        raise ValueError(f"{skill_id}/SKILL.md must start with a YAML front matter block")
    _, front_matter, body = text.split("---", 2)
    meta = yaml.safe_load(front_matter) or {}
    return Skill(id=skill_id, guide=body.strip(), **meta)


@lru_cache
def load_skills() -> dict[str, Skill]:
    skills: dict[str, Skill] = {}
    for skill_file in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        skill_id = skill_file.parent.name
        try:
            skills[skill_id] = parse_skill_markdown(skill_id, skill_file.read_text(encoding="utf-8"))
        except (ValueError, ValidationError, yaml.YAMLError) as exc:
            # A broken skill file is a bug in the repository, not a runtime condition to work around.
            raise RuntimeError(f"Invalid skill definition {skill_file}: {exc}") from exc
    return dict(sorted(skills.items(), key=lambda item: (item[1].order, item[0])))


def list_skills() -> list[Skill]:
    return list(load_skills().values())


def get_skill(skill_id: str) -> Skill:
    skill = load_skills().get(skill_id)
    if not skill:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"未知的面试方向: {skill_id}")
    return skill


def category_quota(skill: Skill, question_count: int) -> list[tuple[str, int]]:
    """How many technical questions each category gets, dropping categories that get none."""
    counts = split_by_weight(question_count, {category.label: category.weight for category in skill.categories})
    return [(label, count) for label, count in counts.items() if count > 0]


def difficulty_quota(skill: Skill, preference: str, question_count: int) -> list[tuple[str, int]]:
    """Question counts per difficulty: the skill's mix, shifted one step towards the chosen difficulty."""
    mix = {difficulty: skill.difficulty_mix.get(difficulty, 0.0) for difficulty in DIFFICULTIES}
    if preference == "简单":
        mix = {"简单": mix["简单"] + mix["中等"] / 2, "中等": mix["中等"] / 2 + mix["困难"] / 2, "困难": mix["困难"] / 2}
    elif preference == "困难":
        mix = {"简单": mix["简单"] / 2, "中等": mix["中等"] / 2 + mix["简单"] / 2, "困难": mix["困难"] + mix["中等"] / 2}
    counts = split_by_weight(question_count, mix)
    return [(difficulty, counts[difficulty]) for difficulty in DIFFICULTIES if counts[difficulty] > 0]
