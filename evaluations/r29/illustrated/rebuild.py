"""Reproduce the hand-edited synthetic example. No DSH, real market or account."""
from pathlib import Path
from tempfile import TemporaryDirectory

from quantpact.daily_images import draw_assets
from quantpact.daily_policy import DailyPolicy
from quantpact.daily_render import render_rehearsal, verified_files
from quantpact.daily_types import Article29, Evidence


def main():
    here = Path(__file__).resolve().parent
    output = here.parents[2] / "var" / "illustrated"
    article = Article29.model_validate_json((here / "article.json").read_bytes())
    evidence = Evidence.model_validate_json((here / "evidence.json").read_bytes())
    if evidence.issue.account_alias != "synthetic":
        raise ValueError("仅适用于随附的合成样刊")
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as tmp:
        policy = DailyPolicy(Path(tmp), "synthetic", None)
        assets = draw_assets(article, evidence, synthetic=True)
        bundle = render_rehearsal(article, evidence, assets, policy)
        files = verified_files(bundle, article, evidence, policy, rehearsal=True)
        for name, data in files.items():
            dest = output / name
            if dest.is_symlink():
                raise ValueError("输出目录不接受符号链接")
            dest.write_bytes(data)
    print(output / "article.html")


if __name__ == "__main__":
    main()
