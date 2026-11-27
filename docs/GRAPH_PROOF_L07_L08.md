# 证明题候选章节：L07 优化 / L08 概率与分布（L04 之后）

> 目标：在 L04 之后的章节里挑两章**适合出证明题**的，把它们的知识图谱与证明靶点调出来。
> 口径：优先看课件里真实出现的 `Proof / Theorem / iff / 反例`，再结合节点数与可判性。

## 为什么是这两章

| 章节 | 页数 | 节点 | 证明/推导标记 | 结论 |
|---|---|---|---|---|
| L05 | 7 | 16 | 6 | 偏计算/算法，证明少 |
| L06 | 6 | 14 | 3 | 偏计算/算法，证明少 |
| L07 | 10 | 22 | 15 | **选** |
| L08 | 10 | 19 | 10 | **选** |
| L09 | 4 | 10 | 5 | 备选：密度高但只有 4 页 |

结论：**L07（优化）+ L08（概率与分布）**。

- L07 的证明材料最集中：minimax 不等式、弱/强对偶、凸性保持、LP/QP 对偶推导；
- L08 有大量可证的恒等式与条件分布：期望线性、方差/协方差公式、仿射传播、独立⇒不相关、高斯条件分布、混合分布；
- L09（信息论）按页计密度也高（5 处/4 页），但只有 10 个节点、4 页，适合作为这两章证明题的延伸，不单独作为两大章。

## 怎么读这两张图

- `★★★` = 原课件有明确命题/证明或完整推导，最适合直接改写成证明题；`★★` = 有可证结论但需要补一步；`—` = 主要是定义/算法，不建议单独出证明题。
- 节点表只列**讲内**前置；跨讲关系见 `docs/GRAPH_CROSS.md`。L07 的入口是 L05/L06（梯度、反向传播），L08 的入口是 L01/L02/L04（矩阵、内积、Cholesky）。

## L07 优化：梯度下降、对偶与凸性

- 页范围：1–10；节点 **22**；证明/推导标记 **15** 处。
- 优先看页：l07-p01、l07-p02、l07-p03、l07-p04、l07-p05、l07-p06、l07-p07、l07-p08、l07-p09
- 结构（讲内前置）：
- 无约束支：optimization_setup → stationary_point；optimization_setup → gradient_descent → {gradient_direction, step_size, momentum, gd_example_quadratic, sgd}
- 约束/对偶支：constrained_optimization → lagrangian → dual_problem → minimax_inequality → weak_duality → strong_duality
- 凸性支：convex_set → convex_function → convex_programming → {linear_programming → lp_dual, quadratic_programming → qp_dual}；convex_function → convexity_preservation

### 节点表

| id | 名称 | 类型 | 出处页 | 前置 | 证明潜力 |
|---|---|---|---|---|---|
| `optimization_setup` | 优化问题的设定（可微、最小化、min f(x)） | concept | l07-p01 | — | — |
| `stationary_point` | 驻点与二阶判据（f′=0 只是必要条件） | concept | l07-p01 | optimization_setup | ★★ |
| `gradient_descent` | 梯度下降：x_{t+1} = x_t − γ ∇f(x_t) | procedure | l07-p01 | optimization_setup、gradient_direction | — |
| `gradient_direction` | 梯度方向垂直于等值线 | concept | l07-p01、l07-p02 | — | — |
| `step_size` | 步长配置（自适应：变差回退、变好试探增大） | concept | l07-p02 | gradient_descent | — |
| `momentum` | 动量梯度下降（累加历史梯度） | procedure | l07-p02 | gradient_descent、step_size | ★★ |
| `gd_example_quadratic` | 算例：二次型上的两步梯度下降 | procedure | l07-p03 | gradient_descent | — |
| `sgd` | 随机梯度下降（mini-batch 经验损失近似期望损失） | concept | l07-p03、l07-p04 | gradient_descent | — |
| `constrained_optimization` | 约束优化与指示函数形式 | concept | l07-p04 | optimization_setup | ★★ |
| `lagrangian` | 拉格朗日函数 L(x,λ) = f(x) + Σλᵢgᵢ(x) | concept | l07-p04 | constrained_optimization | — |
| `dual_problem` | 对偶问题 D(λ) = min_x L(x,λ)，外层 max | concept | l07-p04 | lagrangian | ★★ |
| `minimax_inequality` | Minimax 不等式 max min ≤ min max | concept | l07-p05 | — | ★★★ |
| `weak_duality` | 弱对偶：对偶最优值 ≤ 原问题最优值 | concept | l07-p05 | dual_problem、minimax_inequality | ★★★ |
| `strong_duality` | 强对偶（对偶间隙为 0）与 Slater 条件 | concept | l07-p06 | weak_duality | ★★★ |
| `convex_set` | 凸集（任意两点连线仍在集合内） | concept | l07-p06 | — | ★★ |
| `convex_function` | 凸函数（定义 + 一阶/二阶判据） | concept | l07-p06、l07-p07 | convex_set | ★★★ |
| `convex_programming` | 凸优化问题（凸目标 + 凸约束） | concept | l07-p06、l07-p07 | convex_function、constrained_optimization | ★★ |
| `convexity_preservation` | 凸函数的非负加权和仍是凸函数 | concept | l07-p07 | convex_function | ★★★ |
| `linear_programming` | 线性规划（线性目标 + 线性约束） | concept | l07-p07、l07-p08 | convex_programming | — |
| `lp_dual` | 线性规划的对偶推导 | procedure | l07-p08 | linear_programming、lagrangian | ★★★ |
| `quadratic_programming` | 二次规划（凸二次目标 + 仿射约束） | concept | l07-p09 | convex_programming | — |
| `qp_dual` | 二次规划的对偶推导（Q⁻¹ 形式） | procedure | l07-p09 | quadratic_programming、lagrangian | ★★★ |

### 证明题靶点

| 节点 | 可证命题 | 原文页 | 原文依据（节选） |
|---|---|---|---|
| `minimax_inequality` | 证明对任意二元函数 φ：max_y min_x φ ≤ min_x max_y φ | `l07-p05` | Proof: For any $x_0, y_0$, one can verify: min_x φ(x,y_0) ≤ φ(x_0,y_0) ≤ max_y φ(x_0,y) |
| `weak_duality` | 用 minimax 不等式推出：对偶最优值 ≤ 原问题最优值 | `l07-p05` | optimal value ... for the dual problem is a lower bound of that of the original problem! ⇒ Weak duality |
| `strong_duality` | 说明强对偶成立的两个条件（凸性 + Slater），并解释为什么需要它们 | `l07-p06` | optimal duality gap is zero ... if ① f,g_i are convex ② ∃x, g_i(x)<0 (Slater's condition) |
| `convex_function` | 证明凸函数的定义 ⇔ 一阶条件 ⇔ 二阶条件（Hessian 半正定） | `l07-p06` | f(x) is convex ⇔ ∇²f(x) is positive semidefinite. Second-order condition |
| `convexity_preservation` | 证明两个凸函数的非负加权和仍是凸函数 | `l07-p07` | Theorem: α≥0, f1,f2 convex ⇒ αf1+(1−α)f2 is still convex |
| `lp_dual` | 从拉格朗日函数推导 LP 的对偶：max −bᵀλ, s.t. c+Aᵀλ=0, λ≥0 | `l07-p08` | the dual Lagrangian D(λ) = −λᵀb |
| `qp_dual` | 从拉格朗日函数推导 QP 的对偶目标（含 Q⁻¹） | `l07-p09` | D(λ)=−½(c+Aᵀλ)ᵀQ⁻¹(c+Aᵀλ)−λᵀb |
| `momentum` | 证明动量更新可展开为历史梯度的指数加权和 | `l07-p02` | Δx_{t+1}=−γ_t(∇f)(x_t)ᵀ+αΔx_t = −Σ α^{t−τ}γ_τ(∇f)(x_τ)ᵀ |
| `stationary_point` | 说明 f′=0 只是必要条件；给一个 f′=0 但非最小的例子 | `l07-p01` | f′(x)=0 的根处二阶导符号不同 ⇒ 极小/极大（p01 的 example） |
| `convex_programming` | 证明凸优化问题的局部最优就是全局最优 | `l07-p07` | For convex (loss) function ... all local minimueims are global minimum |

### 样题（可直接改）

1. 证明 minimax 不等式 `max_y min_x φ ≤ min_x max_y φ`，并用它推出弱对偶；再说明强对偶需要什么条件。
2. 给定一个 LP，写出拉格朗日函数并推导对偶问题；证明对偶可行域是 `c+Aᵀλ=0, λ≥0`。
3. 证明两个凸函数的非负加权和仍凸；并举一个非凸函数说明逆命题不成立。
4. 证明动量更新可展开成历史梯度的指数加权和，并解释「方向一致时加速、方向杂乱时稳定」.

## L08 概率与分布：期望、协方差与高斯

- 页范围：1–10；节点 **19**；证明/推导标记 **10** 处。
- 优先看页：l08-p01、l08-p04、l08-p05、l08-p06、l08-p07、l08-p08、l08-p09、l08-p10
- 结构（讲内前置）：
- 概率规则支：prob_space → product_rule → sum_rule → bayes_theorem
- 矩支：expectation → linearity_expectation；expectation → variance → covariance → correlation；variance → empirical_stats；covariance → expectation_variance_rules → affine_transform
- 独立支：product_rule → independence → conditional_independence
- 高斯支：gaussian → gaussian_conditional / gaussian_linear_transform → gaussian_sampling；gaussian + variance → gaussian_mixture

### 节点表

| id | 名称 | 类型 | 出处页 | 前置 | 证明潜力 |
|---|---|---|---|---|---|
| `prob_space` | 概率空间（Ω、事件域、P）与随机变量 | concept | l08-p02 | — | — |
| `product_rule` | 乘积法则 p(x,y) = p(y\|x)p(x) | concept | l08-p01 | prob_space | — |
| `sum_rule` | 求和法则 / 边缘化 p(x) = ∫p(x,y) dy | concept | l08-p01、l08-p03 | prob_space、product_rule | — |
| `bayes_theorem` | 贝叶斯定理（先验、似然、后验、证据） | concept | l08-p01 | product_rule、sum_rule | ★★ |
| `expectation` | 期望 E[g(x)]（连续积分 / 离散加权和） | concept | l08-p03 | prob_space | — |
| `linearity_expectation` | 期望的线性性 E[af+bh] = aE[f]+bE[h] | concept | l08-p03、l08-p04 | expectation | ★★ |
| `variance` | 方差与协方差矩阵 V[x] = E[xxᵀ] − μμᵀ | concept | l08-p04 | expectation | ★★★ |
| `covariance` | 协方差 Cov[x,y] = E[xyᵀ] − E[x]E[y]ᵀ | concept | l08-p05 | variance | ★★ |
| `correlation` | 相关系数 corr ∈ [−1,1] | concept | l08-p05 | covariance | ★★ |
| `empirical_stats` | 经验均值与经验协方差 | concept | l08-p06 | expectation、variance | — |
| `expectation_variance_rules` | 期望/方差的基本运算律 | concept | l08-p06 | linearity_expectation、variance、covariance | ★★★ |
| `affine_transform` | 仿射变换 y = Ax + b 下的均值与协方差 | procedure | l08-p06、l08-p07 | expectation_variance_rules、covariance | ★★★ |
| `independence` | 统计独立 p(x,y) = p(x)p(y) | concept | l08-p07 | product_rule | ★★★ |
| `conditional_independence` | 条件独立 p(x,y\|z) = p(x\|z)p(y\|z) | concept | l08-p07 | independence、bayes_theorem | — |
| `gaussian` | 高斯分布（一元与多元的密度） | concept | l08-p08 | variance、covariance | ★★ |
| `gaussian_conditional` | 高斯的边缘与条件分布（分块协方差） | concept | l08-p08、l08-p09 | gaussian、conditional_independence | ★★★ |
| `gaussian_linear_transform` | 高斯的线性变换与求和仍为高斯 | concept | l08-p09 | gaussian、affine_transform | ★★ |
| `gaussian_sampling` | 从 N(0,I) 采样构造 N(μ,Σ) 的样本 | procedure | l08-p09 | gaussian_linear_transform | ★★ |
| `gaussian_mixture` | 高斯混合（两个高斯的凸组合） | concept | l08-p09、l08-p10 | gaussian、expectation、variance | ★★★ |

### 证明题靶点

| 节点 | 可证命题 | 原文页 | 原文依据（节选） |
|---|---|---|---|
| `expectation_variance_rules` | 证明 E[X+Y]=E[X]+E[Y]（离散情形，逐项重排） | `l08-p06` | Proof: E(X+Y)=Σ_{i,j}(x_i+y_j)P(X=x_i,Y=y_j)=...=E[X]+E[Y] |
| `variance` | 证明 V[x]=E[xxᵀ]−E[x]E[x]ᵀ（展开 (x−μ)(x−μ)ᵀ 再取期望） | `l08-p04` | V_x[x]=E_x[(x−μ)(x−μ)ᵀ]=...=E_x[xxᵀ]−E_x[x]E_x[xᵀ] |
| `covariance` | 证明 Cov[x,y]=Cov[y,x]ᵀ，并说明协方差矩阵半正定 | `l08-p05` | Cov[x,y]=E[xyᵀ]−E[x]E[y]ᵀ=Cov[y,x]ᵀ |
| `affine_transform` | 证明 E[Ax+b]=Aμ+b、V[Ax+b]=AΣAᵀ、Cov[x,y]=ΣAᵀ | `l08-p06` | V_Y[y]=V_X[Ax+b]=A V_X[x] Aᵀ=AΣAᵀ |
| `independence` | 证明独立 ⇒ Cov=0；再给一个 Cov=0 但不独立的反例 | `l08-p07` | X,Y independent ⇔ p(x,y)=p(x)p(y) ⇒ Cov_{X,Y}(x,y)=0 |
| `gaussian_conditional` | 用分块协方差推导 p(x|y) 的均值与协方差（Schur complement） | `l08-p08` | μ_{X|Y}=μ_X+Σ_{XY}Σ_{YY}⁻¹(y−μ_Y); Σ_{X|Y}=Σ_{XX}−Σ_{XY}Σ_{YY}⁻¹Σ_{YX} |
| `gaussian_linear_transform` | 证明独立高斯之和仍是高斯，并给出参数 | `l08-p09` | X+Y∼N(μ_x+μ_y, Σ_x+Σ_y)（独立时） |
| `gaussian_mixture` | 推导两个高斯混合的均值与方差 | `l08-p09` | V[x]=[ασ1²+(1−α)σ2²]+[αμ1²+(1−α)μ2²]−[αμ1+(1−α)μ2]² |
| `gaussian_sampling` | 证明 y=Ax+μ 在 AAᵀ=Σ 时协方差为 Σ（构造性证明） | `l08-p09` | y=Ax+μ, with AAᵀ=AᵀA=Σ |
| `bayes_theorem` | 从乘积法则与求和法则推出贝叶斯公式 | `l08-p01` | p(x|y)=p(y|x)p(x)/p(y) |

### 样题（可直接改）

1. 证明 `E[Ax+b]=Aμ+b` 与 `V[Ax+b]=AΣAᵀ`，并用它推出高斯线性变换的协方差。
2. 证明独立 ⇒ 协方差为零；再给一个协方差为零但不独立的例子（说明逆命题不成立）。
3. 用分块协方差推导高斯条件分布 `p(x|y)` 的均值与协方差（Schur complement）。
4. 推导两个高斯混合的均值与方差；说明它一般不再是高斯。

## 出证明题时要注意（平台约束）

- 证明题的主体是**文字/推导**，锚点只能用 `text` + `manual`（平台没有自动判证明的校验器）；
- 建议每题再配 1–2 个**可机器验的引理**（一个反例、一个数值、一个矩阵等式），用 validator 判，避免整题只能人看；
- 三步校验里用 `precondition`/`property` 让学生交「反例/边界条件」，比让他复述证明更可判；
- 综合证明题可以沿跨讲边走：L04 Cholesky → L08 高斯采样、L05/L06 → L07 梯度、L08 → L09 KL/熵；
- 当前 L07/L08 还没有默认题（按你的要求），在 `/generate` 选对应章节即可开始出。

---

生成方式：从 `data/graph/mathforai-L07/L08.json` 与 `data/kb_mathforai/chunks.jsonl` 取节点、页与原文；证明潜力与靶点为人工标注（依据是课件里出现的 Proof/Theorem/iff）。
