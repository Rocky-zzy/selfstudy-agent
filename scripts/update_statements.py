# -*- coding: utf-8 -*-
"""把六道题的题面公式改成 LaTeX（$...$ / $$...$$），可直接用于 KaTeX。

用法：
    python scripts/update_statements.py           # 只写 seed
    python scripts/update_statements.py --apply   # 同时更新数据库
"""
from __future__ import annotations

import json
import pathlib
import sqlite3
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
SEED = ROOT / "platform" / "seed_paper.json"
DB = ROOT / "data" / "question_bank.db"

NEW = {}

NEW["P1"] = r"""一个压缩系统用线性映射 $y = Wx$ 把三维输入压到二维：

$$W = \begin{bmatrix} 1 & 2 & 3 \\ 2 & 4 & 6 \end{bmatrix}$$

开发者想加一个「恢复」功能：给定输出 $y$，找回所有可能产生它的输入。他提出两个判断：

判断一：因为 $W$ 是线性的，所有能产生同一个 $y$ 的输入组成一个子空间。
判断二：只要再加一个线性方程（比如 $x_1 = 0$），就能唯一恢复输入。

请审查这两个判断，并说明：对给定的 $y = (1,2)$，所有能产生它的输入是什么、这个集合是不是子空间；再加一个线性方程能否唯一恢复；如果不能，给出一个能让恢复唯一的方案并说明理由。必要时可以用特殊值或极端情形来检验你的判断。"""

NEW["P2"] = r"""某数据校准系统要处理两类对象：

- 映射 $f(x) = Ax + b$，其中 $A$ 是矩阵、$b$ 是固定向量；
- 集合 $L = x_0 + U$，其中 $U$ 是一个向量子空间。

开发者提出两个判断：

判断一：因为 $Ax$ 是线性映射，所以 $Ax + b$ 也是线性映射。
判断二：因为 $U$ 是子空间，所以把它平移得到的 $x_0 + U$ 仍然是子空间。

系统会根据对象是否为线性映射或子空间，决定是否直接使用相应的线性代数工具。
请审查这两个判断：说明各自成立的准确条件；条件不满足时给出具体反例，解释错误分类会带来什么数学问题，并给出合理的修正方式。"""

NEW["P3"] = r"""设输入、输出都在 $\mathbb{R}^2$ 中，坐标按列向量记。原坐标（标准基）下，线性映射的矩阵为

$$A = \begin{bmatrix} 2 & 1 \\ 1 & 1 \end{bmatrix}$$

现在给输入空间换一组基：$B = (b_1, b_2) = ((1,0),(1,1))$；给输出空间换一组基：$C = (c_1, c_2) = ((1,1),(0,1))$。记

$$S = \begin{bmatrix} 1 & 1 \\ 0 & 1 \end{bmatrix}, \qquad T = \begin{bmatrix} 1 & 0 \\ 1 & 1 \end{bmatrix}$$

- 若 $z$ 是某个输入在新基 $B$ 下的坐标，则 $Sz$ 是同一个输入在原坐标下的坐标；
- 输出侧同理：$T$ 把新基 $C$ 下的坐标换成原坐标。

开发者提出：只要发生基变换，就可以用熟悉的公式 $\widehat{A} = S^{-1}AS$。但软件必须支持输入与输出采用不同新基的情况，不能只对某一组矩阵碰巧有效。

请为软件设计一套适用于一般可逆基变换的规则：给定 $A$、$S$、$T$，求新基下表示同一个映射的矩阵 $\widehat{A}$；用给定的 $A$、$S$、$T$ 算出 $\widehat{A}$；取一个输入，分别用原坐标和新坐标两条路径验证结果一致；并说明 $\widehat{A} = S^{-1}AS$ 在什么条件下才成立。"""

NEW["P4"] = r"""某预测系统希望用二维误差 $e=(e_1,e_2)$ 衡量模型的表现。两个误差维度存在关联，团队尝试采用二次型评分

$$s_\rho(e) = \sqrt{e^{T} M_\rho e}, \qquad M_\rho = \begin{bmatrix} 1 & \rho \\ \rho & 1 \end{bmatrix}$$

团队提出三个要求：

- 在分量绝对值相同的情况下，同号误差（两个维度同号）应比异号误差（两个维度异号）受到更大的惩罚；
- 不同模型的评分必须来自一个合法的数学范数，进而能定义一致的距离与角度；
- 评分规则应适用于所有二维误差，而不是仅对测试样本有效。

团队当前取 $\rho=1$，理由是“越强的关联越能反映两个维度之间的关系”。另有一项业务要求规定，最终采用的 $\rho$ 应位于 $[0.5, 0.8]$ 之间。
两个候选模型的误差为 $e_A=(1,1)$、$e_B=(1.5,0)$。

请给出一个能够支持系统正式使用的数学方案：判断当前方案是否满足全部要求并说明依据；确定评分成为合法范数的条件，并从业务允许的范围内选出一个可行方案；比较两个模型在新评分与普通欧氏范数下的表现；解释新评分改变模型排序的数学原因，以及使用前仍需明确的前提。"""

NEW["P5"] = r"""一个数据系统需要把三维向量映射到一个由两个特征方向张成的子空间中。系统的目标不是随意输出一个属于该子空间的向量，而是找到与输入向量距离最近的那个向量。

设特征方向组成矩阵

$$B = \begin{bmatrix} 1 & 1 \\ 0 & 1 \\ 1 & 0 \end{bmatrix}, \qquad U = \operatorname{span}\{b_1, b_2\}$$

输入向量为 $x = (1,2,0)$。

某个现有实现直接使用 $BB^{T}x$ 作为投影结果，但系统还没有验证这条公式能否用于任意特征方向。
请为该模块设计一个可以重复使用的数学方案，并用给定数据说明：一般满列秩矩阵 $B$ 下怎样计算最近点；结果与残差是多少；为什么它确实是最近点；$BB^{T}$ 何时能作为投影矩阵、一般情况下实现需要怎样修改。提交时应说明公式成立的条件，以及你依据什么判断投影结果符合任务要求。"""

NEW["P6"] = r"""一个特征处理模块接收若干向量，并使用 Gram–Schmidt 方法构造它们张成空间的标准正交基。

一次运行中，系统收到

$$b_1 = (1,1,0), \qquad b_2 = (1,0,1), \qquad b_3 = (2,1,1)$$

开发人员发现，处理第三个向量时，扣除前两个方向上的投影后，剩余向量变成了零向量；程序随后试图将它单位化，导致错误。
请设计一个能够处理冗余输入方向的正交化流程，并用这组输入说明：问题出在哪一步、原始向量组张成空间的一组标准正交基是什么。再解释零残差意味着什么、为什么不能继续单位化。最后把 $b_3$ 换成 $b_3' = (2,2,1)$，说明原流程是否仍适用，以及向量组张成空间的维数发生了什么变化。"""


def main() -> int:
    doc = json.loads(SEED.read_text(encoding="utf-8"))
    for q in doc["questions"]:
        if q["code"] in NEW:
            q["statement"] = NEW[q["code"]]
    SEED.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("seed updated:", ", ".join(sorted(NEW)))
    if "--apply" in sys.argv:
        con = sqlite3.connect(DB)
        n = 0
        for code, text in NEW.items():
            cur = con.execute("UPDATE questions SET statement=?, updated_at=? WHERE code=?",
                              (text, time.time(), code))
            n += cur.rowcount
        con.commit()
        con.close()
        print("db updated rows:", n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
