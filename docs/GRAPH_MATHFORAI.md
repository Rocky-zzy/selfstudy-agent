# Math for AI 知识图谱总览（L01–L09）

> 由 `scripts/build_math_graph.py --build` 从 `data/graph/mathforai_L0X.py` 生成。
> 每条的 `sources` / `evidence` / `source_line` 都能在 `data/kb_mathforai/` 的对应页里逐字找到。
> 每讲的图只在本讲内连边；跨讲关系单独一层，见 `docs/GRAPH_CROSS.md`。

## 怎么切知识点（口径）

1. **一个节点 = 一个能单独讲、能单独考的点**；太粗（如「线性代数」）或太细（如「某个公式的某个因子」）都算切错。
2. **程序性节点**（`type: procedure`）必须能拆成 3–5 步，每步配 `source_line`（逐字原文），否则说明它其实是概念。
3. **证据必须逐字**：`evidence` 与 `source_line` 都从知识库对应页原样抄；构建脚本回查不到就拒绝写盘。
4. **字段各有用途**：`prerequisites` 决定先讲什么，`broader` 决定讲多全，`contrast` 给易混对象，
   `misconceptions` 给「常见的坑」清单，`keywords` 用来把学生提问匹配到节点。
5. **讲内边与跨讲边分开**：每讲的图只放讲内关系；跨讲的有类型边、复习主线放在 `mathforai_cross.py`（见 `GRAPH_CROSS.md`）。
6. **每页都要被覆盖**：本讲每一页至少被一个节点的 `sources` 或某条 `evidence` 引用（漏页会打印 `[i]` 提示）。

重建：`python scripts/build_notes_kb.py`（转写）→ `python scripts/build_math_graph.py --build`（校验+写讲内 JSON/本文件+跨讲 JSON/`GRAPH_CROSS.md`）。

| 讲 | 标题 | 页 | 节点 | evidence | 跨讲前置 |
|---|---|---|---|---|---|
| L01 | AIAA 2711 · L01 Affine Space and its Generation | 1–8 | 15 | 16 | — |
| L02 | AIAA 2711 · L02 Analytic Geometry 1: Norm, Inner Product and Positive Definite | 1–8 | 16 | 18 | L01: vector_space · basis · linear_mapping |
| L03 | AIAA 2711 · L03 Analytic Geometry 3: Projection of Vectors | 1–6 | 9 | 12 | L01: linear_mapping · subspace · basis · affine_space；L02: inner_product · orthogonality · orthogonal_matrix |
| L04 | AIAA 2711 · L04 Matrix Decomposition 1 (Eigen-decomposition and SVD) | 1–8 | 25 | 13 | L01: vector_space · linear_mapping · basis · rank · kernel_image；L02: inner_product · orthogonal_matrix · positive_definite_matrix；L03: projection · orthogonal_projection |
| L05 | AIAA 2711 · L05 Vector Calculus: Differential and Gradient | 1–7 | 16 | 10 | L01: linear_mapping · mv_product_columns；L02: norm · inner_product；L04: eigendecomposition · svd |
| L06 | AIAA 2711 · L06 Backpropagation and Automatic Differentiation | 1–6 | 14 | 9 | L01: mv_product_columns · linear_mapping；L05: derivative · partial_derivative · chain_rule_partial · jacobian |
| L07 | AIAA 2711 · L07 Optimization: Gradient Descent and Constrained Optimization | 1–10 | 22 | 14 | L02: inner_product · positive_definite_matrix；L05: gradient · gradient_computation · linear_approximation；L06: backprop_recursion · weight_gradient |
| L08 | AIAA 2711 · L08 Probability and Distributions | 1–10 | 19 | 16 | L01: linear_mapping · mv_product_columns；L02: inner_product · positive_definite_matrix；L04: cholesky · eigendecomposition；L05: gradient；L07: optimization_setup |
| L09 | AIAA 2711 · L09 Basics of Information Theory | 1–4 | 10 | 13 | L08: expectation · gaussian · probability；L07: optimization_setup |

## AIAA 2711 · L01 Affine Space and its Generation（mathforai-L01）

- 页范围：1–8；来源：`Note 01 AIAA2711 Affine Space and its Generation.pdf`

| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |
|---|---|---|---|---|---|
| `group` | 群与阿贝尔群 | concept | l01-p01、l01-p02 | — | 3 |
| `vector_space` | 向量空间（两种运算 + 分配律） | concept | l01-p02 | group | 3 |
| `subspace` | 向量子空间（U ⊆ V 且继承运算） | concept | l01-p02 | vector_space | 2 |
| `linear_combination` | 线性组合 Σλᵢxᵢ | concept | l01-p03 | vector_space | 2 |
| `linear_independence` | 线性无关 / 线性相关 | concept | l01-p03 | linear_combination | 3 |
| `span` | 张成 / 生成集（Span(A) = V） | concept | l01-p03 | linear_combination | 2 |
| `basis` | 基（最小生成集 = 线性无关 + 张成） | concept | l01-p03 | linear_independence、span | 3 |
| `dimension` | 维数 dim(V) = 基向量个数 | concept | l01-p03 | basis | 2 |
| `mv_product_columns` | 矩阵-向量乘 = 列的线性组合（列空间视角） | procedure | l01-p04 | span、linear_combination | 2 |
| `linear_mapping` | 线性映射 φ(λx+ψy)=λφ(x)+ψφ(y) | concept | l01-p04 | vector_space | 3 |
| `rank` | 秩与满秩（三种情形：换坐标/上采样/下采样） | concept | l01-p04、l01-p05 | linear_mapping、mv_product_columns | 3 |
| `basis_change` | 基变换（Â = T⁻¹AφS；相似是 S⁻¹AφS） | procedure | l01-p06 | linear_mapping、basis | 3 |
| `kernel_image` | 核（null space）与像（column space） | concept | l01-p06、l01-p07 | linear_mapping | 3 |
| `affine_space` | 仿射子空间 L = x₀ + U | concept | l01-p07、l01-p08 | subspace | 3 |
| `affine_mapping` | 仿射映射 φ(x) = a + φ(x)（线性 + 平移） | concept | l01-p08 | linear_mapping、affine_space | 2 |

**mv_product_columns** 的步骤：
1. 把 x 的分量看成列向量的权重
2. 把 W 的列看成输出方向
3. 结论：结果落在 W 的列空间

**basis_change** 的步骤：
1. 从 B̃ 坐标换到 B 坐标（作用 S）
2. 用原基下的矩阵 A_φ 作用
3. 换到 C̃ 坐标（作用 T⁻¹）
4. 合并成 Ã_φ = T⁻¹A_φS

**关键证据（逐字原文）**：
- `l01-p01`：Consider a set $G$ and an operation: $\otimes: G \times G \mapsto G$ defined on $G$. Then $G: (G, \otimes)$ is called a group if the following hold:
- `l01-p02`：② Example: $(\mathbb{R},\cdot)$ is not a group: find counterexample
- `l01-p02`：A real-valued vector space $V = (V, +, \cdot)$ is a set with two operations:
- `l01-p02`：Then $U := (U, +, \cdot)$ is called a vector subspace of $V$ if
- `l01-p03`：① Linearly independent: only trivial solution exists; i.e. $\lambda_1 = \lambda_2 = \dots = \lambda_k = 0$
- `l01-p03`：$\Rightarrow A$ is called a spanning/generating set of $V$, denoted by $\text{Span}(A) = V$
- `l01-p03`：① basis: a set of linear independent vectors that spans $V$
- `l01-p03`：③ Dimension: the number of basis vector; denoted by $\dim(V)$
- `l01-p04`：$\implies \tilde{W}\vec{x}$ is a vector within the span of column vectors of $\tilde{W}$
- `l01-p04`：a mapping $\phi: \tilde{V} \to \tilde{W}$ is a linear mapping if
- `l01-p04`：important property: rank($\tilde{W}$) = $\min\{m, n\}$, then we say $W$ has full rank
- `l01-p05`：$\Rightarrow$ what if $\tilde{W}$ ~~is not~~ does not have full rank?
- `l01-p06`：$$\Rightarrow \tilde{A}_\phi = T^{-1} A_\phi S$$
- `l01-p07`：Kernel: $\ker(\phi) := \{\vec{v} \in V \mid A\vec{v} = \vec{0}_W\}$ Null Space
- `l01-p07`：$$L = \vec{x}_0 + U := \{\vec{x}_0 + \vec{u} \mid \vec{u} \in U\}$$
- `l01-p08`：\phi(\vec{x}) = \vec{a} + \phi(\vec{x}) \quad \text{translation vector}

## AIAA 2711 · L02 Analytic Geometry 1: Norm, Inner Product and Positive Definite（mathforai-L02）

- 页范围：1–8；来源：`Note 02 AIAA2711 Analytic Geometry 1.pdf`
- 跨讲前置（只声明、不连边）：L01: vector_space · basis · linear_mapping

| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |
|---|---|---|---|---|---|
| `norm` | 范数及其三条公理 | concept | l02-p01 | — | 3 |
| `common_norms` | 常见范数：ℓ1（曼哈顿）、ℓ2（欧氏）、ℓ∞ | concept | l02-p01 | norm | 3 |
| `bilinear_map` | 双线性映射（对两个自变量分别线性） | concept | l02-p02 | — | 2 |
| `inner_product` | 内积（双线性 + 对称 + 正定） | concept | l02-p02 | bilinear_map | 3 |
| `inner_product_matrix` | 内积的矩阵表示 x̂ᵀAŷ（Gram 矩阵） | concept | l02-p03 | inner_product | 3 |
| `positive_definite_matrix` | 对称正定矩阵与半正定 | concept | l02-p03 | inner_product | 3 |
| `inner_product_pd_theorem` | 定理：内积 ⇔ 对称正定矩阵（且 M = NᵀN） | concept | l02-p04 | inner_product_matrix、positive_definite_matrix | 2 |
| `induced_norm` | 由正定矩阵诱导的范数 ‖x‖_M = √(xᵀMx) | procedure | l02-p04 | inner_product、norm、positive_definite_matrix | 2 |
| `cauchy_schwarz` | Cauchy–Schwarz 不等式 |⟨x,y⟩| ≤ ‖x‖‖y‖ | concept | l02-p05 | induced_norm | 3 |
| `distance` | 距离 d(x,y) = ‖x−y‖ | concept | l02-p05 | norm、inner_product | 2 |
| `metric` | 度量（metric）的三条公理 | concept | l02-p07 | distance | 3 |
| `angle` | 夹角（cosθ = ⟨x,y⟩/(‖x‖‖y‖)） | concept | l02-p07 | cauchy_schwarz、distance | 3 |
| `orthogonality` | 正交与标准正交 | concept | l02-p07 | angle、inner_product | 2 |
| `orthogonal_matrix` | 正交矩阵（AᵀA = AAᵀ = I，保持长度） | concept | l02-p07、l02-p08 | orthogonality | 3 |
| `function_inner_product` | 函数内积（积分形式） | concept | l02-p08 | inner_product | 2 |
| `convolution` | 卷积 u*v(t) = ∫f(τ)g(t−τ)dτ（结果是函数） | concept | l02-p08 | function_inner_product | 3 |

**induced_norm** 的步骤：
1. 证绝对齐次
2. 令 M = NᵀN，把 ‖x+y‖² 展开
3. 收尾得到三角不等式

**关键证据（逐字原文）**：
- `l02-p01`：1) \(\|\lambda \vec{x}\| = |\lambda| \|\vec{x}\|\) : absolute homogeneous (red note) first stretch, compute norm \(\Leftrightarrow\) applying stretching effect on the norm
- `l02-p01`：(2) \(\ell_2\) norm (Euclidean Norm)
- `l02-p02`：1) $f(\lambda \vec{x} + \psi \vec{y}, \vec{z}) = \lambda f(\vec{x}, \vec{z}) + \psi f(\vec{y}, \vec{z})$ (linear in 1st argument)
- `l02-p02`：$f$ is called an inner product on $V$ if
- `l02-p03`：we call a symmetric matrix $A$ satisfying this condition as positive definite matrix.
- `l02-p03`：$A = \begin{bmatrix} <b_1, b_1> & \dots & <b_1, b_n> \\ \vdots & & \vdots \\ <b_n, b_1> & \dots & <b_n, b_n> \end{bmatrix}$
- `l02-p04`：\(\langle \cdot, \cdot \rangle : V \times V \to \mathbb{R}\) is an inner product if and only if there exists a symmetric, positive definite matrix \(A \in \mathbb{R}^{n \times n}\) with
- `l02-p04`：\|\lambda \vec{x}\|_M = \sqrt{\lambda \vec{x}^T M \lambda \vec{x}} = |\lambda| \sqrt{\vec{x}^T M \vec{x}} = |\lambda| \|\vec{x}\|_M \quad \checkmark
- `l02-p06`：Remark: length of a vector is related to the norm selected, length may be different if norm is different.
- `l02-p05`：the induced norm $\|\cdot\|$ satisfies the Cauchy-Schwarz inequality $|\langle \vec{x}, \vec{y} \rangle| \le \|\vec{x}\| \|\vec{y}\|$
- `l02-p06`：Remark: length of a vector is related to the norm selected, length may be different if norm is different.
- `l02-p05`：$$d(\vec{x}, \vec{y}) := \|\vec{x} - \vec{y}\| = \sqrt{\langle \vec{x} - \vec{y}, \vec{x} - \vec{y} \rangle}$$
- `l02-p07`：is called a metric, which satisfies:
- `l02-p07`：$$\cos(\theta) = \frac{<\vec{x}, \vec{y}>}{\|\vec{x}\|\|\vec{y}\|} \quad \Rightarrow \theta: \text{angle between } \vec{x} \text{ and } \vec{y}.$$
- `l02-p07`：A square matrix $A \in \mathbb{R}^{n \times n}$ is an orthogonal matrix iff its columns are orthonormal. so that
- `l02-p08`：Remark: Transformations by orthogonal matrices do NOT change the length of a vector
- `l02-p08`：the inner product of $u$ and $v$ is defined as $\langle u, v \rangle := \int_a^b u(x)v(x)dx$, with $a, b < \infty$
- `l02-p08`：$$u*v(t) = \int_0^t f(\tau)g(t-\tau)d\tau \quad \text{not a value, but a function}$$

## AIAA 2711 · L03 Analytic Geometry 3: Projection of Vectors（mathforai-L03）

- 页范围：1–6；来源：`Note 03 AIAA2711 Analytic Geometry 3.pdf`
- 跨讲前置（只声明、不连边）：L01: linear_mapping · subspace · basis · affine_space；L02: inner_product · orthogonality · orthogonal_matrix

| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |
|---|---|---|---|---|---|
| `projection` | 投影的定义（π² = π，幂等） | concept | l03-p01 | — | 3 |
| `least_squares` | 最近的元素：残差与 U 正交 | concept | l03-p01、l03-p02 | projection | 2 |
| `projection_1d` | 一维投影：λ = bᵀx / bᵀb，Pπ = bbᵀ/‖b‖² | procedure | l03-p01 | least_squares | 3 |
| `projection_matrix` | 投影矩阵 P = B(BᵀB)⁻¹Bᵀ | procedure | l03-p02 | projection_1d | 3 |
| `rank_ata` | rank(AᵀA) = rank(A)（用零空间相等证明） | concept | l03-p02 | projection_matrix | 3 |
| `orthogonal_projection` | 正交投影（幂等 + 对称） | concept | l03-p01、l03-p02 | projection、least_squares | 2 |
| `gram_schmidt` | Gram–Schmidt 正交化 | procedure | l03-p03、l03-p04 | projection_1d | 3 |
| `affine_projection` | 投影到仿射空间（先平移、再投回） | procedure | l03-p04 | projection | 2 |
| `rotation` | 旋转矩阵（R(θ)，保距保角，n≥3 不可交换） | concept | l03-p04、l03-p05 | projection_matrix | 3 |

**projection_1d** 的步骤：
1. 写出残差与 b 正交的条件
2. 展开成 λ 的方程
3. 解出 λ
4. 写成投影矩阵

**projection_matrix** 的步骤：
1. 把投影写成 Bλ
2. 用正交条件列出 Bᵀ(x−Bλ)=0
3. 解出 λ=(BᵀB)⁻¹Bᵀx
4. 得到 P=B(BᵀB)⁻¹Bᵀ

**gram_schmidt** 的步骤：
1. 取 u₁ = b₁
2. u₂ 减去在 u₁ 上的投影
3. 对 b_k 减去在已有 u_i 上的所有投影
4. 归一化 e_i = u_i / ‖u_i‖

**affine_projection** 的步骤：
1. 把 x 平移到 U 的原点：x − x₀
2. 投影到方向空间 U
3. 把结果平移回 L

**关键证据（逐字原文）**：
- `l03-p01`：A linear mapping $\pi: V \rightarrow U$ is called a projection if $\pi^2 = \pi \circ \pi = \pi$
- `l03-p01`：$\iff \lambda = \frac{\langle \vec{x}, \vec{b} \rangle}{\langle \vec{b}, \vec{b} \rangle} = \frac{\vec{b}^T \vec{x}}{\vec{b}^T \vec{b}}$
- `l03-p01`：$\pi_U(\vec{x}) = \lambda \vec{b} = \vec{b} \lambda = \vec{b} \cdot \frac{\vec{b}^T \vec{x}}{||\vec{b}||^2} = \frac{\vec{b} \vec{b}^T}{||\vec{b}||^2} \vec{x} \Rightarrow P_\pi = \frac{\vec{b} \vec{b}^T}{||\vec{b}||^2}$
- `l03-p02`：$\text{rank}(A) + \text{null}(A) = n$
- `l03-p02`：Since $B$ consists of basis of $U$ (linear independent) $\implies B$ is full rank.
- `l03-p02`：$\implies \pi_U(\vec{x}) = B\vec{\lambda} = B(B^T B)^{-1} B^T \vec{x} \implies \text{projection matrix } P_{\pi} = B(B^T B)^{-1} B^T$
- `l03-p03`：$\vec{u}_k = \vec{b}_k - \pi_{\text{span}[\vec{u}_1, \dots, \vec{u}_{k-1}]}(\vec{b}_k) = \vec{b}_k - \sum_{i=1}^{k-1} \pi_{\vec{u}_i}(\vec{b}_k)$
- `l03-p04`：$$ \Rightarrow \pi_L(\vec{x}) = \vec{x}_0 + \pi_U(\vec{x} - \vec{x}_0) $$
- `l03-p04`：$$ R(\theta) = [\phi(\vec{e}_1) \quad \phi(\vec{e}_2)] = \begin{bmatrix} \cos\theta & -\sin\theta \\ \sin\theta & \cos\theta \end{bmatrix} $$
- `l03-p05`：1) Preserve distances: $\forall \vec{x}, \vec{y} \in V, \ \|\vec{x} - \vec{y}\| = \|R_\Theta(\vec{x}) - R_\Theta(\vec{y})\|$
- `l03-p05`：3) for $n \ge 3$, rotation matrices are not commutative, i.e.
- `l03-p06`：projection on an affine space : projection + translation

## AIAA 2711 · L04 Matrix Decomposition 1 (Eigen-decomposition and SVD)（mathforai-L04）

- 页范围：1–8；来源：`Note 04 AIAA2711 Matrix Decomposition 1.pdf`
- 补充材料：`Note 04 AIAA2711 Supplemental Material Full rank and defective.pdf`、`Note 04 Supplemental Material AIAA2711 Matrix approximation and cholesky approximation.pdf`
- 跨讲前置（只声明、不连边）：L01: vector_space · linear_mapping · basis · rank · kernel_image；L02: inner_product · orthogonal_matrix · positive_definite_matrix；L03: projection · orthogonal_projection

| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |
|---|---|---|---|---|---|
| `matrix_effect` | 矩阵对输入-输出关系的影响（为什么要做分解） | concept | l04-p01 | — | 2 |
| `eigen_pair` | 特征值与特征向量（A x = λ x） | concept | l04-p01、l04-p02 | — | 3 |
| `characteristic_polynomial` | 特征多项式 p_A(λ) = det(A − λI) | concept | l04-p02 | eigen_pair、det_trace | 2 |
| `det_trace` | 行列式与迹（含 2×2、3×3 计算） | concept | l04-p02 | — | 2 |
| `eigenvalue_computation` | 求特征值与特征向量（按定义算） | procedure | l04-p01、l04-p02 | eigen_pair、characteristic_polynomial | 3 |
| `algebraic_multiplicity` | 代数重数 am(λ) | concept | l04-p03 | characteristic_polynomial | 2 |
| `eigenspace` | 特征空间 E_λ | concept | l04-p03 | eigen_pair | 2 |
| `eigenspectrum` | 谱（eigenspectrum）= 全部特征值的集合 | concept | l04-p03 | eigen_pair | 2 |
| `geometric_multiplicity` | 几何重数 gm(λ) = dim(E_λ) | concept | l04-p03、l04-p04 | eigenspace | 2 |
| `defective_matrix` | 缺陷矩阵（不足 n 个线性无关特征向量） | concept | l04-p03、l04-p04、l04s1-p01 | geometric_multiplicity、algebraic_multiplicity | 3 |
| `full_rank_vs_defective` | 满秩与无缺陷不是一回事（补充材料澄清） | concept | l04s1-p01 | defective_matrix | 2 |
| `distinct_eigenvalue_independent` | 定理：n 个互异特征值 ⇒ 特征向量线性无关 | concept | l04-p03、l04-p04 | eigen_pair | 2 |
| `symmetric_orthogonal_eigenvectors` | 对称矩阵不同特征值的特征向量正交 | concept | l04-p04 | eigen_pair | 2 |
| `spectral_theorem` | 谱定理（实对称矩阵有标准正交特征基，特征值全实） | concept | l04-p04 | symmetric_orthogonal_eigenvectors、eigenspace | 2 |
| `spd_positive_eigenvalues` | 对称正定矩阵的特征值全为正实数 | concept | l04-p04 | eigen_pair | 2 |
| `eigendecomposition` | 特征分解 A = P D P⁻¹（对称时 A = P D Pᵀ） | procedure | l04-p05 | eigen_pair、distinct_eigenvalue_independent | 3 |
| `diagonalizable` | 可对角化（相似于对角阵） | concept | l04-p05 | eigendecomposition、defective_matrix | 2 |
| `svd` | 奇异值分解 A = U Σ Vᵀ（任意矩阵） | concept | l04-p05、l04-p06 | eigen_pair、spectral_theorem | 3 |
| `singular_values` | 奇异值 σ_i 与左右奇异向量 | concept | l04-p06 | svd | 2 |
| `svd_construction` | 构造 SVD：V、Σ、U 怎么来 | procedure | l04-p06、l04-p07 | svd、eigendecomposition、spectral_theorem | 3 |
| `symmetric_svd_eigen` | 对称正定时 SVD 与特征分解一致 | concept | l04-p06 | svd、eigendecomposition、spd_positive_eigenvalues | 2 |
| `spectral_norm` | 谱范数 ‖A‖₂（最大拉伸倍数） | concept | l04s2-p01 | singular_values | 2 |
| `low_rank_approximation` | 低秩近似 Â(k) = Σᵢ₌₁ᵏ σᵢ uᵢ vᵢᵀ | procedure | l04s2-p01 | svd、singular_values | 3 |
| `eckart_young` | Eckart–Young 定理（低秩近似最优且误差 = σ_{k+1}） | concept | l04s2-p01、l04s2-p02 | low_rank_approximation、spectral_norm | 2 |
| `cholesky` | Cholesky 分解 A = L Lᵀ（对称正定） | procedure | l04s2-p03 | spd_positive_eigenvalues | 3 |

**eigenvalue_computation** 的步骤：
1. 写出 A − λI 并令其行列式为 0
2. 解特征方程得到特征值
3. 把每个 λ 代回 A x = λ x 解特征向量

**eigendecomposition** 的步骤：
1. 对每个特征值求特征向量
2. 把特征向量排成 P、特征值排成 D
3. 写出 A = P D P⁻¹（对称时用 P D Pᵀ）
4. 解释三步：换基 → 拉伸 → 换回

**svd_construction** 的步骤：
1. 算 AᵀA 的特征分解，得到 V 与 σᵢ²
2. 取 σᵢ = √λᵢ 并按降序排列
3. 用 uᵢ = (1/σᵢ) A vᵢ 得到左奇异向量
4. r 之后的 uᵢ 任取与前面正交的单位向量

**low_rank_approximation** 的步骤：
1. 把 A 写成奇异值外积之和
2. 截断到前 k 项得到 Â(k)
3. 按奇异值降序取前 k 项（最优性由 Eckart–Young 保证）

**cholesky** 的步骤：
1. 从 a₁₁ 开根定 l₁₁，再逐列解 l₂₁、l₃₁ 等
2. 继续解剩余元素（对角取正根）

**关键证据（逐字原文）**：
- `l04-p01`：$\Rightarrow$ how $W$ affects the input-output relation
- `l04-p01`：Let $A \in \mathbb{R}^{n \times n}$ be a square matrix, then 1) $\lambda \in \mathbb{R}$ is an eigenvalue of $A$ and $\vec{x} \in \mathbb{R}^n \setminus \{\vec{0}\}$ is the corresponding eigenvector of $A$, if $A\vec{x} = \lambda\vec{x}$
- `l04-p02`：$p_A(\lambda) := \det(A - \lambda I)$
- `l04-p03`：⑤ Defective matrix: A square matrix $A \in \mathbb{R}^{n \times n}$ is defective if it processes fewer than $n$ linearly independent eigenvector.
- `l04-p04`：Theorem 3: (Spectral Theorem) If $A \in \mathbb{R}^{n \times n}$ is symmetric, then there exists an orthonormal basis of the corresponding vector space $V$, which consists of eigenvector of A, and each eigenvalue is real.
- `l04-p05`：$\Rightarrow A = PDP^{-1}$ (symmetric $A$: $A = PDP^T$, Thm 3) Eigendecomposition
- `l04-p06`：$\Rightarrow V^T = P^T$ (eigenvectors of $A^T A$), $\sigma_i^2 = \lambda_i$ (eigenvalue of $A^T A$)
- `l04-p07`：\Rightarrow \vec{u}_i = \frac{1}{\sigma_i} A \vec{V}_i$
- `l04s1-p01`：$\Rightarrow$ non-defective and full rank is not equivalent.
- `l04s2-p01`：\|A\|_2 = \max_{\vec{x} \in \mathbb{R}^n} \frac{\|A\vec{x}\|_2}{\|\vec{x}\|_2}
- `l04s2-p01`：① $\hat{A}(k) = \arg\min_{\text{rank}(B)=k} \|A - B\|_2$ (best approximation)
- `l04s2-p03`：A symmetric, positive definite matrix $A$ can be factorized into a product $A = LL^T$, where $L$ is a lower-triangular matrix with positive diagonal elements.
- `l04-p08`：- direction of only "stretching" effect

## AIAA 2711 · L05 Vector Calculus: Differential and Gradient（mathforai-L05）

- 页范围：1–7；来源：`Note 05 AIAA2711 Differential and Gradient.pdf`
- 跨讲前置（只声明、不连边）：L01: linear_mapping · mv_product_columns；L02: norm · inner_product；L04: eigendecomposition · svd

| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |
|---|---|---|---|---|---|
| `optimization_goal` | 训练 = 搜索使损失最小的参数（为什么要梯度） | concept | l05-p01 | — | 2 |
| `derivative` | 一元导数（差商的极限） | concept | l05-p01 | — | 2 |
| `derivative_rules` | 常用求导法则（幂/三角/指数/对数 + 乘积/商） | concept | l05-p01 | derivative | 2 |
| `chain_rule` | 链式法则（一元复合函数） | procedure | l05-p01、l05-p02 | derivative、derivative_rules | 3 |
| `partial_derivative` | 偏导数（只对一个变量求导，其余固定） | concept | l05-p02 | derivative | 2 |
| `gradient` | 梯度 ∇f（偏导排成的行向量） | concept | l05-p02 | partial_derivative | 2 |
| `gradient_computation` | 求梯度：逐个偏导再排成行向量 | procedure | l05-p02、l05-p03 | gradient、chain_rule | 3 |
| `gradient_shapes` | 梯度的形状规则（行/列向量与 Jacobian 的维度） | concept | l05-p03 | gradient | 3 |
| `chain_rule_partial` | 多元链式法则（梯度 × Jacobian） | procedure | l05-p03 | partial_derivative、gradient | 3 |
| `jacobian` | 向量值函数的梯度 = Jacobian（m × n） | concept | l05-p04 | gradient、chain_rule_partial | 2 |
| `matrix_gradient` | 矩阵求导：结果按 (m×n)×(p×q) 张量理解 | concept | l05-p04、l05-p05 | jacobian | 2 |
| `matrix_gradient_case` | 算例：d(Ax)/dA 与 d(RᵀR)/dR | procedure | l05-p05 | matrix_gradient | 2 |
| `gradient_identities` | 常用矩阵求导恒等式（Matrix Cookbook） | concept | l05-p06 | gradient、matrix_gradient | 2 |
| `taylor_series` | 一元泰勒级数（在 x₀ 处展开） | concept | l05-p06 | derivative_rules | 3 |
| `multivariable_taylor` | 多元泰勒级数（k 阶导与 δ 张量缩并） | concept | l05-p06 | taylor_series、gradient | 2 |
| `linear_approximation` | 一阶泰勒 = 线性近似 f(x₀) + ∇f(x₀)(x − x₀) | concept | l05-p06 | taylor_series、gradient | 2 |

**chain_rule** 的步骤：
1. 拆成内层 f 与外层 g
2. 分别求外导与内导
3. 相乘得到复合函数的导数
4. 用同样三步处理 logistic 函数

**gradient_computation** 的步骤：
1. 把函数看成内层 g 与外层 f 的复合
2. 对每个变量分别用链式法则求偏导
3. 把偏导排成行向量
4. 处理多项式例子（直接偏导）

**chain_rule_partial** 的步骤：
1. 写出一阶全导数（每条路径求和）
2. 看出它是梯度乘中间变量的 Jacobian
3. 把中间变量对自变量的偏导排成矩阵

**matrix_gradient_case** 的步骤：
1. 固定 i，写出 fᵢ = Σⱼ Aᵢⱼ xⱼ
2. 认出只有第 i 行有非零偏导
3. 把 M 个块堆成完整的梯度张量

**关键证据（逐字原文）**：
- `l05-p01`：Def: Consider a univariate function $y = f(x)$, $x, y \in \mathbb{R}$.
- `l05-p01`：$\frac{df}{dx} := \lim_{\delta x \to 0} \frac{f(x+\delta x) - f(x)}{\delta x}$
- `l05-p02`：Remark: $\sigma(x) = \frac{1}{1+e^{-x}}$ is standard Logistic function, $\sigma'(x) = \sigma(x)(1-\sigma(x))$
- `l05-p02`：$d$: gradient $\Rightarrow$ $\nabla_x f = \frac{df}{d\vec{x}} = \left[ \frac{\partial f(\vec{x})}{\partial x_1} \quad \frac{\partial f(\vec{x})}{\partial x_2} \quad \dots \quad \frac{\partial f(\vec{x})}{\partial x_n} \right] \in \mathbb{R}^{1 \times n}$ (row vector)
- `l05-p03`：Reason: row vector representation is more natural, without requiring transposing
- `l05-p04`：$\leftarrow$ collection of all first-order partial derivative of a vector function $\vec{f}$
- `l05-p04`：In general, compute the gradient of an $m \times n$ matrix $A$ w.r.t. a $p \times q$ matrix $B$, the Jacobian $J$ would be $(m \times n) \times (p \times q)$ (4-dimensional tensor)
- `l05-p06`：$$T_\infty(x) = \sum_{k=0}^\infty \frac{f^{(k)}(x_0)}{k!} (x - x_0)^k$$
- `l05-p06`：$$f(x) = f(x_0) + (\nabla_x f)(\vec{x}_0) (\vec{x} - \vec{x}_0)$$
- `l05-p07`：Optimization $\longrightarrow$ searching direction

## AIAA 2711 · L06 Backpropagation and Automatic Differentiation（mathforai-L06）

- 页范围：1–6；来源：`Note 06 Backpropagation and Automatic Differentiation.pdf`
- 跨讲前置（只声明、不连边）：L01: mv_product_columns · linear_mapping；L05: derivative · partial_derivative · chain_rule_partial · jacobian

| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |
|---|---|---|---|---|---|
| `fnn_notation` | 前馈网络的记号（L、Mℓ、W、b、z、a） | concept | l06-p01 | — | 2 |
| `activation_functions` | 常见激活函数（sigmoid、tanh、ReLU、softplus、maxout） | concept | l06-p01 | fnn_notation | 3 |
| `dz_dw` | ∂z/∂W_ij：只在第 i 个位置是 a_j（其余为 0） | concept | l06-p02 | fnn_notation | 2 |
| `dz_db` | ∂z/∂b = I（bias 的局部导数是单位阵） | concept | l06-p02 | fnn_notation | 2 |
| `error_term` | 误差项 δ⁽ℓ⁾ = ∂L/∂z⁽ℓ⁾ | concept | l06-p03 | fnn_notation | 2 |
| `backprop_chain` | 逐元素链式法则：∂L/∂W_ij = ∂z/∂W_ij · ∂L/∂z | procedure | l06-p02、l06-p03 | dz_dw、error_term | 2 |
| `backprop_recursion` | 误差项的递归：δ⁽ℓ⁾ = f′ ⊙ (W⁽ℓ⁺¹⁾ δ⁽ℓ⁺¹⁾) | procedure | l06-p03 | error_term、dz_dw、hadamard | 3 |
| `hadamard` | Hadamard 积（逐元素相乘 ⊙） | concept | l06-p03 | — | 2 |
| `outer_product` | 外积 a ⊗ b = a bᵀ | concept | l06-p04 | — | 2 |
| `weight_gradient` | 权重梯度 ∂L/∂W = δ aᵀ（外积） | concept | l06-p03、l06-p04 | error_term、outer_product | 2 |
| `bias_gradient` | 偏置梯度 ∂L/∂b = δ | concept | l06-p04 | error_term、dz_db | 2 |
| `training_procedure` | 反向传播训练五步 | procedure | l06-p04 | backprop_recursion、weight_gradient、bias_gradient | 2 |
| `vanishing_gradient` | 梯度消失 / 爆炸（连乘 f′ 的后果） | concept | l06-p04、l06-p05 | backprop_recursion | 3 |
| `autodiff` | 自动微分：在计算图上反向传播 | procedure | l06-p05、l06-p06 | backprop_chain、hadamard | 3 |

**backprop_chain** 的步骤：
1. 把 ∂L/∂W_ij 拆成两个偏导相乘
2. 认出 ∂z/∂W_ij 只在第 i 个位置有 a_j
3. 相乘得到 δᵢ aⱼ（第 (i,j) 个元素）

**backprop_recursion** 的步骤：
1. 定义误差项 δ⁽ℓ⁾
2. 把 δ⁽ℓ⁾ 写成对 δ⁽ℓ⁺¹⁾ 的链式
3. 代入 ∂z/∂a = W⁽ℓ⁺¹⁾
4. 代入 ∂a/∂z = diag(f′)
5. 合并成 f′ ⊙ (W δ) 的形式

**training_procedure** 的步骤：
1. 取一个训练样本
2. 前向算出每层的 z 与 a
3. 反向逐层算误差 δ
4. 算每层的 ∂L/∂W 与 ∂L/∂b
5. 按梯度更新 W 与 b

**autodiff** 的步骤：
1. 把函数拆成基本运算并连成计算图
2. 对每个基本运算求局部导数
3. 反向按路径把局部导数相乘再相加
4. 代入具体 x 值得到数值导数

**关键证据（逐字原文）**：
- `l06-p01`：We need $\frac{\partial \mathcal{L}(\vec{y}, \hat{y})}{\partial W^{(\ell)}}$, $\frac{\partial \mathcal{L}(\vec{y}, \hat{y})}{\partial \vec{b}^{(\ell)}}$ for any $\ell \in [1, L]$! ($y$ is complicated!)
- `l06-p02`：$$ \frac{\partial L(\vec{y}, \hat{\vec{y}})}{\partial W_{ij}^{(\ell)}} = \frac{\partial \vec{z}^{(\ell)}}{\partial W_{ij}^{(\ell)}} \cdot \frac{\partial L(\vec{y}, \hat{\vec{y}})}{\partial \vec{z}^{(\ell)}} \quad (\text{w.r.t. each element in } W) $$
- `l06-p03`：denoted by $\vec{\delta}^{(l)} = \frac{\partial L(\vec{y}, \hat{\vec{y}})}{\partial \vec{z}^{(l)}} \in \mathbb{R}^{M_l \times 1}$
- `l06-p03`：$$ = f'_l(\vec{z}^{(l)}) \odot (W^{(l+1)} \vec{\delta}^{(l+1)}) $$
- `l06-p04`：= \vec{\delta}^{(e)} (\vec{a}^{(e-1)})^T.
- `l06-p04`：Summarize: Procedure for training with backpropagation.
- `l06-p05`：② if $f'_e(z) > 1 \implies L \uparrow, g^{(l)} \to \infty$ (grow exponentially!)
- `l06-p05`：$\implies$ Automatic differentiation over computational graph.
- `l06-p06`：$$ \frac{\partial f}{\partial a} = \frac{\partial f}{\partial b} \cdot \frac{\partial b}{\partial a} + \frac{\partial f}{\partial c} \cdot \frac{\partial c}{\partial a} = \frac{\partial f}{\partial b} \cdot \exp(a) + \frac{\partial f}{\partial c} \cdot 1 $$

## AIAA 2711 · L07 Optimization: Gradient Descent and Constrained Optimization（mathforai-L07）

- 页范围：1–10；来源：`Note 07 AIAA2711 Optimization.pdf`
- 跨讲前置（只声明、不连边）：L02: inner_product · positive_definite_matrix；L05: gradient · gradient_computation · linear_approximation；L06: backprop_recursion · weight_gradient

| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |
|---|---|---|---|---|---|
| `optimization_setup` | 优化问题的设定（可微、最小化、min f(x)） | concept | l07-p01 | — | 2 |
| `stationary_point` | 驻点与二阶判据（f′=0 只是必要条件） | concept | l07-p01 | optimization_setup | 3 |
| `gradient_descent` | 梯度下降：x_{t+1} = x_t − γ ∇f(x_t) | procedure | l07-p01 | optimization_setup、gradient_direction | 3 |
| `gradient_direction` | 梯度方向垂直于等值线 | concept | l07-p01、l07-p02 | — | 2 |
| `step_size` | 步长配置（自适应：变差回退、变好试探增大） | concept | l07-p02 | gradient_descent | 3 |
| `momentum` | 动量梯度下降（累加历史梯度） | procedure | l07-p02 | gradient_descent、step_size | 3 |
| `gd_example_quadratic` | 算例：二次型上的两步梯度下降 | procedure | l07-p03 | gradient_descent | 3 |
| `sgd` | 随机梯度下降（mini-batch 经验损失近似期望损失） | concept | l07-p03、l07-p04 | gradient_descent | 3 |
| `constrained_optimization` | 约束优化与指示函数形式 | concept | l07-p04 | optimization_setup | 2 |
| `lagrangian` | 拉格朗日函数 L(x,λ) = f(x) + Σλᵢgᵢ(x) | concept | l07-p04 | constrained_optimization | 2 |
| `dual_problem` | 对偶问题 D(λ) = min_x L(x,λ)，外层 max | concept | l07-p04 | lagrangian | 2 |
| `minimax_inequality` | Minimax 不等式 max min ≤ min max | concept | l07-p05 | — | 2 |
| `weak_duality` | 弱对偶：对偶最优值 ≤ 原问题最优值 | concept | l07-p05 | dual_problem、minimax_inequality | 2 |
| `strong_duality` | 强对偶（对偶间隙为 0）与 Slater 条件 | concept | l07-p06 | weak_duality | 3 |
| `convex_set` | 凸集（任意两点连线仍在集合内） | concept | l07-p06 | — | 2 |
| `convex_function` | 凸函数（定义 + 一阶/二阶判据） | concept | l07-p06、l07-p07 | convex_set | 3 |
| `convex_programming` | 凸优化问题（凸目标 + 凸约束） | concept | l07-p06、l07-p07 | convex_function、constrained_optimization | 2 |
| `convexity_preservation` | 凸函数的非负加权和仍是凸函数 | concept | l07-p07 | convex_function | 2 |
| `linear_programming` | 线性规划（线性目标 + 线性约束） | concept | l07-p07、l07-p08 | convex_programming | 2 |
| `lp_dual` | 线性规划的对偶推导 | procedure | l07-p08 | linear_programming、lagrangian | 3 |
| `quadratic_programming` | 二次规划（凸二次目标 + 仿射约束） | concept | l07-p09 | convex_programming | 2 |
| `qp_dual` | 二次规划的对偶推导（Q⁻¹ 形式） | procedure | l07-p09 | quadratic_programming、lagrangian | 2 |

**gradient_descent** 的步骤：
1. 任选初值 x₀
2. 按 −γ∇f(x_t) 更新
3. 重复直到函数值不再下降

**momentum** 的步骤：
1. 在更新里加入 α Δx_t
2. 写出 Δx 的递推
3. 展开成历史梯度的加权和

**gd_example_quadratic** 的步骤：
1. 写出二次型的梯度公式
2. 代入 x₀ 算出梯度
3. 按 x₁ = x₀ − γ∇f(x₀)ᵀ 更新

**lp_dual** 的步骤：
1. 写拉格朗日函数
2. 对 x 求导令 0 得到对偶约束
3. 得到对偶目标 D(λ)=−λᵀb

**qp_dual** 的步骤：
1. 写拉格朗日函数
2. 对 x 求导解出 x* = −Q⁻¹(c+Aᵀλ)
3. 代回得到对偶目标函数

**关键证据（逐字原文）**：
- `l07-p01`：Remark: ① assuming that the objective function is differentiable
- `l07-p01`：$\vec{X}_{t+1} = \vec{X}_t - \gamma_t (\nabla f)(\vec{X}_t)^T$
- `l07-p01`：The gradient points in a direction orthogonal to the contour lines of the function (解释转下页).
- `l07-p02`：$\vec{x}_{t+1} = \vec{x}_t - \gamma_t (\nabla f)(\vec{x}_t)^T + \alpha \Delta \vec{x}_t$
- `l07-p03`：Solution: Use empirical loss to approximate expected loss
- `l07-p04`：$$L(x, \lambda) = f(x) + \sum_{i=1}^m \lambda_i g_i(x)$$
- `l07-p04`：$$= f(x) + \vec{\lambda}^T \vec{g}(x), \quad \vec{\lambda} = [\lambda_1, \dots, \lambda_m]^T, \vec{g}(x) = [g_1(x), \dots, g_m(x)]$$
- `l07-p05`：$$\max_y \min_x \varphi(x,y) \le \min_x \max_y \varphi(x,y).$$
- `l07-p06`：② $\exists x$, such that $g_i(x) < 0,\ \forall i\in[1,m]$ (Slater's condition)
- `l07-p06`：$$f(x) \text{ is convex} \iff \nabla_x^2 f(x) \text{ is positive semidefinite.} \quad \text{Second-order condition}$$
- `l07-p07`：Theorem: Given a nonnegative real $\alpha \geqslant 0$ and two convex functions $f_1$ and $f_2$, then $\alpha f_1 + (1-\alpha) f_2$ is still convex.
- `l07-p08`：Therefore, the dual optimization problem is
- `l07-p10`：weak duality
- `l07-p09`：$$\Rightarrow \vec{x} = -Q^{-1}(\vec{c} + A^T \vec{\lambda}) \quad (Q \text{ is invertible})$$

## AIAA 2711 · L08 Probability and Distributions（mathforai-L08）

- 页范围：1–10；来源：`Note 08 Probability and Distribution.pdf`
- 跨讲前置（只声明、不连边）：L01: linear_mapping · mv_product_columns；L02: inner_product · positive_definite_matrix；L04: cholesky · eigendecomposition；L05: gradient；L07: optimization_setup

| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |
|---|---|---|---|---|---|
| `prob_space` | 概率空间（Ω、事件域、P）与随机变量 | concept | l08-p02 | — | 2 |
| `product_rule` | 乘积法则 p(x,y) = p(y|x)p(x) | concept | l08-p01 | prob_space | 2 |
| `sum_rule` | 求和法则 / 边缘化 p(x) = ∫p(x,y) dy | concept | l08-p01、l08-p03 | prob_space、product_rule | 3 |
| `bayes_theorem` | 贝叶斯定理（先验、似然、后验、证据） | concept | l08-p01 | product_rule、sum_rule | 3 |
| `expectation` | 期望 E[g(x)]（连续积分 / 离散加权和） | concept | l08-p03 | prob_space | 3 |
| `linearity_expectation` | 期望的线性性 E[af+bh] = aE[f]+bE[h] | concept | l08-p03、l08-p04 | expectation | 2 |
| `variance` | 方差与协方差矩阵 V[x] = E[xxᵀ] − μμᵀ | concept | l08-p04 | expectation | 3 |
| `covariance` | 协方差 Cov[x,y] = E[xyᵀ] − E[x]E[y]ᵀ | concept | l08-p05 | variance | 3 |
| `correlation` | 相关系数 corr ∈ [−1,1] | concept | l08-p05 | covariance | 3 |
| `empirical_stats` | 经验均值与经验协方差 | concept | l08-p06 | expectation、variance | 3 |
| `expectation_variance_rules` | 期望/方差的基本运算律 | concept | l08-p06 | linearity_expectation、variance、covariance | 3 |
| `affine_transform` | 仿射变换 y = Ax + b 下的均值与协方差 | procedure | l08-p06、l08-p07 | expectation_variance_rules、covariance | 3 |
| `independence` | 统计独立 p(x,y) = p(x)p(y) | concept | l08-p07 | product_rule | 3 |
| `conditional_independence` | 条件独立 p(x,y|z) = p(x|z)p(y|z) | concept | l08-p07 | independence、bayes_theorem | 3 |
| `gaussian` | 高斯分布（一元与多元的密度） | concept | l08-p08 | variance、covariance | 3 |
| `gaussian_conditional` | 高斯的边缘与条件分布（分块协方差） | concept | l08-p08、l08-p09 | gaussian、conditional_independence | 3 |
| `gaussian_linear_transform` | 高斯的线性变换与求和仍为高斯 | concept | l08-p09 | gaussian、affine_transform | 3 |
| `gaussian_sampling` | 从 N(0,I) 采样构造 N(μ,Σ) 的样本 | procedure | l08-p09 | gaussian_linear_transform | 3 |
| `gaussian_mixture` | 高斯混合（两个高斯的凸组合） | concept | l08-p09、l08-p10 | gaussian、expectation、variance | 3 |

**affine_transform** 的步骤：
1. 求 E[y] = A E[x] + b
2. 求 V[y] = A Σ Aᵀ
3. 求 Cov[x,y] = Σ Aᵀ

**gaussian_sampling** 的步骤：
1. 先从标准正态 N(0,I) 采样
2. 用满足 AAᵀ=Σ 的 A 变换并加均值
3. 用 Cholesky 分解求出 A

**关键证据（逐字原文）**：
- `l08-p01`：(1) Product Rule: $p(\vec{x}, \vec{y}) = p(\vec{y} \mid \vec{x}) \cdot p(\vec{x}) = p(\vec{x} \mid \vec{y}) \cdot p(\vec{y})$
- `l08-p01`：$$p(\vec{x} \mid \vec{y}) = \frac{p(\vec{y} \mid \vec{x}) p(\vec{x})}{p(\vec{y})}$$
- `l08-p02`：⑦ Probability Space: $(\Omega, \mathcal{A}, P)$. $\quad$ Event 给概率值, $P_X$ 是分布.
- `l08-p03`：$$E_X[g(x)] = \int_{\mathcal{X}} g(x)p(x)dx \quad (\text{continuous case})$$
- `l08-p04`：&= E_x[\vec{x}\vec{x}^T] - E_x[\vec{x}]E_x[\vec{x}^T] \quad \leftarrow \text{可以拿出来}
- `l08-p05`：$$\text{Cov}[\vec{x}, \vec{y}] = \mathbb{E}[\vec{x}\vec{y}^T] - \mathbb{E}[\vec{x}]\mathbb{E}[\vec{y}]^T = \text{Cov}[\vec{y}, \vec{x}]^T \in \mathbb{R}^{D \times E}$$
- `l08-p05`：$$\text{corr}[X, Y] := \frac{\text{Cov}[X, Y]}{\sqrt{\mathbb{V}[X]\mathbb{V}[Y]}} \in [-1, 1] \quad \begin{cases} > 0, \text{positive correlated} \\ < 0, \text{negative correlated} \end{cases}$$
- `l08-p06`：empirical covariance: $\Sigma := \frac{1}{N} \sum_{i=1}^N (x_i - \bar{x})(x_i - \bar{x})^T \in \mathbb{R}^{D \times D}$
- `l08-p06`：(1) $\oplus \ E[\vec{x} \pm \vec{y}] = E[\vec{x}] \pm E[\vec{y}]$
- `l08-p06`：(4) $V_Y[\vec{y}] = V_X[A\vec{x} + \vec{b}] \overset{\text{①}}{=} V_X[A\vec{x}] \overset{\text{②}}{=} A V_X[\vec{x}] A^T = A \Sigma A^T$
- `l08-p07`：\(X, Y\) are statistically independent \(\iff p(\vec{x},\vec{y}) = p(\vec{x})p(\vec{y})\)
- `l08-p08`：probability density function: $p(x|\mu, \sigma^2) = \frac{1}{\sqrt{2\pi\sigma^2}} \exp\left(-\frac{(x-\mu)^2}{2\sigma^2}\right)$
- `l08-p08`：$p(\vec{x}|\vec{\mu}, \Sigma) = (2\pi)^{-\frac{D}{2}} \det(\Sigma)^{-\frac{1}{2}} \exp\left(-\frac{1}{2}(\vec{x}-\vec{\mu})^T \Sigma^{-1} (\vec{x}-\vec{\mu})\right)$
- `l08-p09`：$$Y\sim\mathcal{N}(A\mu,\ A\Sigma A^T)$$
- `l08-p09`：Step 2: Compute $\vec{y}=A\vec{x}+\vec{\mu}$, with $AA^T=A^TA=\Sigma$.
- `l08-p09`：consider $p(x)=\alpha p_1(x)+(1-\alpha)p_2(x)$ (应该也是Gaussian).

## AIAA 2711 · L09 Basics of Information Theory（mathforai-L09）

- 页范围：1–4；来源：`Note 09 Information Theory.pdf`
- 跨讲前置（只声明、不连边）：L08: expectation · gaussian · probability；L07: optimization_setup

| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |
|---|---|---|---|---|---|
| `self_information` | 自信息 I(x) = −log p(x) | concept | l09-p01 | — | 3 |
| `entropy` | 熵 H(X) = E[−log p(x)] | concept | l09-p01 | self_information | 3 |
| `joint_entropy` | 联合熵 H(X,Y) | concept | l09-p02 | entropy | 2 |
| `conditional_entropy` | 条件熵 H(X|Y) = H(X,Y) − H(Y) | procedure | l09-p02 | joint_entropy、entropy | 3 |
| `mutual_information` | 互信息 I(X;Y)（给定一个后另一个的不确定性下降量） | concept | l09-p02 | conditional_entropy、entropy | 3 |
| `cross_entropy` | 交叉熵 H(p,q) = −Σ p log q | concept | l09-p02 | entropy | 3 |
| `kl_divergence` | KL 散度 KL(p,q) = H(p,q) − H(p) | concept | l09-p02、l09-p03 | cross_entropy、entropy | 3 |
| `gibbs_inequality` | Gibbs 不等式（KL ≥ 0 的证明） | concept | l09-p03 | kl_divergence | 2 |
| `js_divergence` | JS 散度（对称化，但有 log2 平台） | concept | l09-p03、l09-p04 | kl_divergence | 3 |
| `wasserstein_distance` | Wasserstein 距离（最优传输） | concept | l09-p04 | — | 3 |

**conditional_entropy** 的步骤：
1. 写出条件熵定义
2. 把 log p(x|y) 拆成 log p(x,y) − log p(y)
3. 用 Σₓ p(x,y)=p(y) 化成 H(X,Y)−H(Y)

**关键证据（逐字原文）**：
- `l09-p01`：$$I(x) = -\log p(x)$$
- `l09-p01`：$$H(X) = \mathbb{E}_X[I(x)] = \mathbb{E}_X[-\log p(x)] = -\sum_{x \in \mathcal{X}} p(x) \log p(x)$$
- `l09-p01`：(2) uniform distribution: $H(x)$ is maximal
- `l09-p02`：① Joint Entropy: $H(X,Y) = -\sum_{x\in\mathcal{X}}\sum_{y\in\mathcal{Y}} p(x,y)\log p(x,y)$
- `l09-p02`：$$I(X;Y) = \sum_{x\in\mathcal{X}}\sum_{y\in\mathcal{Y}} p(x,y)\log\frac{p(x,y)}{p(x)p(y)}$$
- `l09-p02`：$$H(p,q) = \mathbb{E}_p[-\log q(x)]$$
- `l09-p02`：$$KL(p,q) = H(p,q) - H(p)$$
- `l09-p03`：$$\implies -KL(p,q) \le 0 \implies KL(p,q) \ge 0$$
- `l09-p03`：$$\implies -\sum_x p(x) \log q(x) \ge -\sum_x p(x) \log p(x) \impliedby \text{Gibbs inequality}$$
- `l09-p03`：$$JS(p,q) = \frac{1}{2} KL(p,m) + \frac{1}{2} KL(q,m), \text{ with } m = \frac{1}{2}(p+q)$$
- `l09-p03`：$$= \frac{1}{2} \sum_x p(x) \log 2 + \frac{1}{2} \sum_x q(x) \log 2 = \log 2 \text{ constant!}$$
- `l09-p04`：$$W_p(q_1, q_2) = \left( \inf_{\gamma(x,y) \in \Gamma(q_1, q_2)} E_{(x,y) \sim \gamma(x,y)} [d(x,y)^p] \right)^{\frac{1}{p}}$$
- `l09-p04`：Fulfilling the definition of distance thus more robust during the training process.

