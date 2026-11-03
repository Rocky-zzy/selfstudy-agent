# Math for AI 知识图谱总览（L01–L03）

> 由 `scripts/build_math_graph.py` 从 `data/graph/mathforai_L01_L03.py` 生成并校验。
> 每条的 source_line / evidence 都能在 `knowledge_base/` 的对应页里逐字找到。
> **只覆盖 L01–L03，不建跨章节**（用户 2026-10-17 定）。

## AIAA 2711 · L01 Affine Spaces（mathforai-L01）

- 页范围：1–8；来源：`Lecture Slides S2026_Lecture 1 Affine Spaces Lecture Note.md`

| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |
|---|---|---|---|---|---|
| `group` | 群（group）与阿贝尔群 | concept | l01-p01、l01-p02 | — | 3 |
| `vector_space` | 向量空间（vector space） | concept | l01-p02 | group | 2 |
| `subspace` | 子空间（subspace） | concept | l01-p02 | vector_space | 2 |
| `linear_combination` | 线性组合（linear combination） | concept | l01-p02、l01-p03 | vector_space | 1 |
| `linear_independence` | 线性无关 / 线性相关 | concept | l01-p03 | linear_combination | 3 |
| `span` | 生成集 / 张成（span, generating set） | concept | l01-p03 | linear_combination | 3 |
| `basis` | 基（basis = 最小生成集） | concept | l01-p03 | linear_independence、span | 3 |
| `dimension` | 维数（dimension） | concept | l01-p03 | basis | 1 |
| `linear_mapping` | 线性映射（linear mapping） | concept | l01-p04 | vector_space | 3 |
| `mv_product_columns` | 矩阵-向量乘 = 列的线性组合（列空间视角） | procedure | l01-p03、l01-p04 | span、linear_combination | 2 |
| `rank` | 秩（rank）与满秩的三种情形 | concept | l01-p04、l01-p05 | linear_mapping、mv_product_columns | 3 |
| `kernel_image` | 核（kernel / null space）与像（image / column space） | concept | l01-p06、l01-p07 | linear_mapping | 3 |
| `basis_change` | 基变换（similarity / equivalence of matrices） | procedure | l01-p05、l01-p06 | linear_mapping、basis | 3 |
| `affine_space` | 仿射子空间（affine subspace / linear manifold） | concept | l01-p07 | subspace | 3 |
| `affine_mapping` | 仿射映射（affine mapping） | concept | l01-p08 | linear_mapping、affine_space | 2 |

**mv_product_columns** 的步骤：
1. 把 x 的每个分量看成权重
2. 把 W 的每一列看成输出方向
3. 说明 Wx 落在 W 的列空间内

**basis_change** 的步骤：
1. 从 B̃ 坐标换到 B 坐标（作用 S）
2. 用原基下的矩阵 A_φ 作用
3. 换到 C̃ 坐标（作用 T^{-1}）
4. 合并成 Â = T^{-1}A_φ S

**关键证据（逐字原文）**：
- `l01-p02`：Let ① A vector space $V = (v, +, \cdot)$ ; ② $U \subseteq V$ and $U \neq \emptyset$ real subset
- `l01-p04`：a mapping $\phi: V \mapsto W$ is a linear mapping if
- `l01-p05`：what if $\tilde{W}$ does not have full rank?
- `l01-p06`：$\widehat{A_\phi} = T^{-1}A_\phi S$
- `l01-p07`：$$ \underline{L} = \vec{x}_0 + U := \{ \vec{x}_0 + \vec{u} \mid \vec{u} \in U \} $$
- `l01-p08`：$$ \phi'(\vec{x}) = \vec{a} + \phi(\vec{x}) \quad \text{translation vector} $$

## AIAA 2711 · L02 Norm, Inner Product and Positive Definite（mathforai-L02）

- 页范围：1–7；来源：`Lecture Slides S2026_Lecture 2 Analytic Geometry Norm, Inner Product and Positive Dfinite Lecture Note.md`
- 跨节前置（只声明、不连边）：L01: vector_space · basis

| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |
|---|---|---|---|---|---|
| `norm` | 范数（norm）及其三条公理 | concept | l02-p01 | — | 3 |
| `l1_l2_norm` | l1 范数（曼哈顿）与 l2 范数（欧氏） | concept | l02-p01 | norm | 2 |
| `inner_product` | 内积（inner product：双线性 + 对称 + 正定） | concept | l02-p01、l02-p02 | — | 3 |
| `positive_definite_matrix` | 对称正定矩阵（与半正定） | concept | l02-p03、l02-p04 | inner_product | 3 |
| `inner_product_matrix` | 内积的矩阵表示 xᵀAy（Gram 矩阵） | concept | l02-p02、l02-p03 | inner_product | 2 |
| `positif_definite_matrix` | 定理：内积 ⇔ 对称正定矩阵（且 M = AᵀA） | concept | l02-p04 | inner_product_matrix、positive_definite_matrix | 2 |
| `induced_norm` | 由内积/正定矩阵诱导的范数 ‖x‖_M = √(xᵀMx) | procedure | l02-p04、l02-p05 | inner_product、norm、positive_definite_matrix | 2 |
| `distance` | 距离 d(x,y) = ‖x-y‖ | concept | l02-p05 | norm | 2 |
| `metric` | 度量（metric）的三条公理 | concept | l02-p05 | distance | 3 |
| `angle` | 夹角（由内积定义 cosθ） | concept | l02-p06 | inner_product、norm | 3 |
| `orthogonality` | 正交 / 标准正交（orthogonal / orthonormal） | concept | l02-p06 | angle、inner_product | 2 |
| `orthogonal_matrix` | 正交矩阵（AᵀA = I，且保持长度） | concept | l02-p06 | orthogonality | 3 |
| `function_inner_product` | 函数内积（积分形式） | concept | l02-p07 | inner_product | 2 |

**induced_norm** 的步骤：
1. 证绝对齐次
2. 证三角不等式
3. 证正定

**关键证据（逐字原文）**：
- `l02-p01`：(1) $\|\lambda \vec{x}\| = |\lambda| \cdot \|\vec{x}\|$ absolute homogeneous
- `l02-p02`：$f$ is called an inner product on $V$, if.
- `l02-p03`：Theorem 1: For any $A \in \mathbb{R}^{n \times n}$ , $A^T A$ is positive semidefinite
- `l02-p04`：is an inner product if and only if there exists a symmetric, positive definite matrix
- `l02-p05`：distance between any vectors
- `l02-p06`：A^T A = A A^T = I

## AIAA 2711 · L03 Projection of Vector（mathforai-L03）

- 页范围：1–5；来源：`Lecture Slides S2026_Lecture 3 Analytic Geometry Projection of Vector.md`
- 跨节前置（只声明、不连边）：L01: linear_mapping · subspace · basis · affine_space；L02: inner_product · orthogonality · orthogonal_matrix

| id | 名称 | 类型 | 出处页 | 前置 | 易错点 |
|---|---|---|---|---|---|
| `projection` | 投影的定义（π² = π） | concept | l03-p01 | — | 2 |
| `least_squares` | 最近的元素：残差与 U 正交 | concept | l03-p01、l03-p02 | projection | 2 |
| `projection_1d` | 一维投影：λ = bᵀx / bᵀb | procedure | l03-p01 | projection | 2 |
| `projection_matrix` | 投影矩阵（P = B(BᵀB)⁻¹Bᵀ） | procedure | l03-p02 | projection_1d | 3 |
| `orthogonal_projection` | 正交投影（幂等 + 对称） | concept | l03-p01、l03-p02 | projection | 2 |
| `gram_schmidt` | Gram–Schmidt 正交化 | procedure | l03-p03、l03-p04 | projection_1d | 3 |
| `affine_projection` | 投影到仿射空间（先平移再投回） | procedure | l03-p04 | projection | 2 |
| `rotation` | 旋转矩阵（R(θ)，保持距离与夹角，3 维不可交换） | concept | l03-p04、l03-p05 | matrix_linear_map | 3 |
| `matrix_linear_map` | 矩阵 = 线性映射（按标准基的像组成列） | concept | l01-p04、l03-p04 | — | 2 |

**projection_1d** 的步骤：
1. 写出残差与 b 正交的条件
2. 解出系数 λ
3. 写出投影向量

**projection_matrix** 的步骤：
1. 写成 Bλ 的形式
2. 用正交条件列出 Bᵀ(x - Bλ) = 0
3. 解出 λ = (BᵀB)⁻¹Bᵀx
4. 得到 P = B(BᵀB)⁻¹Bᵀ

**gram_schmidt** 的步骤：
1. 取 u₁ = b₁
2. 把 b₂ 减去在 u₁ 上的投影
3. 对 b_k 减去在已有 u_i 上的所有投影
4. 单位化 e_i = u_i / ‖u_i‖

**affine_projection** 的步骤：
1. 把 x 平移到 U 的原点：x - x₀
2. 投影到方向空间 U
3. 把结果平移回 L

**关键证据（逐字原文）**：
- `l03-p01`：A linear mapping $\pi : V \mapsto U$ is called a projection if $\pi^2 = \pi \circ \pi = \pi$
- `l03-p01`：$\iff \lambda = \frac{\langle \vec{x}, \vec{b} \rangle}{\langle \vec{b}, \vec{b} \rangle} = \frac{\vec{b}^T \vec{x}}{\vec{b}^T \vec{b}}$
- `l03-p02`：P_\pi=B\,(B^{T}B)^{-1}B^{T}
- `l03-p02`：rank$(A)$ + nullity$(A)=n$
- `l03-p03`：$$\vec u_3 = \vec b_3 - \pi_{\operatorname{span}(\vec u_1, \vec u_2)}(\vec b_3)
- `l03-p04`：$$ \implies \pi_L(\vec{x}) = \vec{x}_0 + \pi_U(\vec{x} - \vec{x}_0) \quad \vec{x}_0 = 0 \quad \vec{x}_0 $$
- `l03-p05`：for $n \geq 3$, rotation matrices are NOT commutative

