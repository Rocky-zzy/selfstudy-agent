# Math for AI 跨讲知识图（L01–L09）

> 由 `scripts/build_math_graph.py --build` 从 `data/graph/mathforai_cross.py` 生成。
> 跨讲边只在已有节点之间连；每条边带 `why`（为什么连）和两讲的页码 `anchors`（回原文核对）。
> 主线的每一步必须是相邻节点：同讲内的关系，或一条跨讲边（构建脚本会检查）。

| 边 | 主线 | 讲对（无向） | 边类型 |
|---|---|---|---|
| 57 | 8 | 18 | 应用 34；前置 14；类比 4；推广 2；对照 2；特例 1 |

## 复习主线

每条主线是一份复习/综合题骨架：按 path 走一遍，再挑 `钩子` 做综合题。

### 几何主线：从「长度」到「最近点」再到「最优低秩近似」（`geometric_chain`）

**目标**：把 L01 的向量空间、L02 的内积、L03 的投影、L04 的低秩近似串成同一套「正交/投影」语言。

路径：
1. `L01:vector_space` 向量空间（两种运算 + 分配律）
2. `L02:inner_product` 内积（双线性 + 对称 + 正定）
3. `L02:orthogonality` 正交与标准正交
4. `L03:least_squares` 最近的元素：残差与 U 正交
5. `L03:projection_matrix` 投影矩阵 P = B(BᵀB)⁻¹Bᵀ
6. `L04:low_rank_approximation` 低秩近似 Â(k) = Σᵢ₌₁ᵏ σᵢ uᵢ vᵢᵀ

综合题钩子：
- 给出三种等价写法（min‖x−Bλ‖、Bᵀ(x−Bλ)=0、P=B(BᵀB)⁻¹Bᵀ），让学生证明它们说的是同一个最近点。
- 给定 A 的前 k 个左奇异向量，说明逐列正交投影为何得到截断 SVD；再解释最佳低秩近似是在秩 ≤ k 的矩阵集合上求最小误差。
- 反例题：把 B 换成列相关的矩阵，(BᵀB)⁻¹ 不存在——此时最近点还唯一吗？投影矩阵该怎么修？

**推荐组合** `L03:projection_matrix` 投影矩阵 P = B(BᵀB)⁻¹Bᵀ × `L04:low_rank_approximation` 低秩近似 Â(k) = Σᵢ₌₁ᵏ σᵢ uᵢ vᵢᵀ

给出数据矩阵及主要左奇异方向，让学生选择用于压缩的投影，提交近似矩阵和重构依据。把低秩近似选出的固定子空间写成投影矩阵，再用它逐列重构。

### 分解主线：谱定理 → 特征分解 → SVD → 低秩 → Cholesky（`decomposition_chain`）

**目标**：同一张矩阵的四种「拆法」，比较各自的存在条件与几何意义（换基-拉伸-换基 / 旋转-拉伸-旋转 / 三角）。

路径：
1. `L02:orthogonal_matrix` 正交矩阵（AᵀA = AAᵀ = I，保持长度）
2. `L04:spectral_theorem` 谱定理（实对称矩阵有标准正交特征基，特征值全实）
3. `L04:eigendecomposition` 特征分解 A = P D P⁻¹（对称时 A = P D Pᵀ）
4. `L04:svd` 奇异值分解 A = U Σ Vᵀ（任意矩阵）
5. `L04:low_rank_approximation` 低秩近似 Â(k) = Σᵢ₌₁ᵏ σᵢ uᵢ vᵢᵀ
6. `L04:cholesky` Cholesky 分解 A = L Lᵀ（对称正定）

综合题钩子：
- 给定一个 2×2 对称正定矩阵，分别写谱分解、SVD、Cholesky，并验证 A=PDPᵀ=UΣVᵀ=LLᵀ。
- 反例题：举一个非对称矩阵，说明特征分解可以不存在、但 SVD 一定存在；再问「可对角化」与「满秩」的关系。
- 综合题：用 SVD 证明 ‖A‖₂=σ₁，再用它说明低秩近似的误差为什么是 σ_{k+1}。

**推荐组合** `L02:orthogonal_matrix` 正交矩阵（AᵀA = AAᵀ = I，保持长度） × `L04:spectral_theorem` 谱定理（实对称矩阵有标准正交特征基，特征值全实）

给实对称矩阵及候选的特征向量矩阵，让学生审核声称的正交谱分解，提交可用分解和矩阵核验。候选列方向须构成标准正交特征基，才能用转置完成谱重构。

### 梯度主线：梯度 → 误差项 → 反向传播 → 梯度下降（`gradient_chain`）

**目标**：把 L05 的链式法则落到 L06 的网络结构上，再到 L07 的迭代更新——一条「求导→传回去→走一步」的流水线。

路径：
1. `L05:gradient` 梯度 ∇f（偏导排成的行向量）
2. `L06:error_term` 误差项 δ⁽ℓ⁾ = ∂L/∂z⁽ℓ⁾
3. `L06:backprop_chain` 逐元素链式法则：∂L/∂W_ij = ∂z/∂W_ij · ∂L/∂z
4. `L06:weight_gradient` 权重梯度 ∂L/∂W = δ aᵀ（外积）
5. `L07:gradient_descent` 梯度下降：x_{t+1} = x_t − γ ∇f(x_t)
6. `L07:momentum` 动量梯度下降（累加历史梯度）

综合题钩子：
- 对一个两层网络手算 ∂L/∂W⁽¹⁾：先写 δ⁽¹⁾，再写外积，最后写一步更新。
- 比较反向传播与自动微分：同一函数分别用计算图反传和手写链式法则，结果应一致（维度也要对）。
- 设计一个梯度消失的例子（sigmoid 深层），说明动量/SGD 各能缓解哪一部分问题。

**推荐组合** `L06:weight_gradient` 权重梯度 ∂L/∂W = δ aᵀ（外积） × `L07:gradient_descent` 梯度下降：x_{t+1} = x_t − γ ∇f(x_t)

给小型网络某一层的激活和误差项，让学生提交一次权重更新并解释更新的符号与维度。用误差项和前一层激活的外积得到梯度，再把这个矩阵代入更新式。

### 概率—信息主线：期望 → 熵 → KL → 训练目标（`probability_information_chain`）

**目标**：用期望表达熵和交叉熵，再用 KL 与交叉熵之差解释固定目标分布时的训练目标。

路径：
1. `L08:expectation` 期望 E[g(x)]（连续积分 / 离散加权和）
2. `L09:entropy` 熵 H(X) = E[−log p(x)]
3. `L09:kl_divergence` KL 散度 KL(p,q) = H(p,q) − H(p)
4. `L07:optimization_setup` 优化问题的设定（可微、最小化、min f(x)）

综合题钩子：
- 给定真实分布 p 与模型 q：算 H(p)、H(p,q)、KL(p,q)，并证明最小化 H(p,q) 等价于最小化 KL(p,q)。
- 举一个 KL(p,q)≠KL(q,p) 的例子，说明「KL 不是距离」，再解释它为什么仍能当损失。
- 用高斯参数化 p、q 推导 KL 的闭式——需要 L08 的多元高斯与协方差。

**推荐组合** `L09:kl_divergence` KL 散度 KL(p,q) = H(p,q) − H(p) × `L07:optimization_setup` 优化问题的设定（可微、最小化、min f(x)）

给定固定目标分布和几组候选模型，让学生选择训练目标和最佳候选，并解释换损失何时保留同一最优解。交叉熵和 KL 相差固定目标分布的熵，常数项决定两个优化目标具有相同的排序。

### 采样主线：高斯 → 线性变换 → 从 N(0,I) 采样 → Cholesky（`sampling_chain`）

**目标**：用协方差传播和矩阵分解从标准正态构造具有指定均值与正定协方差的高斯样本。

路径：
1. `L08:gaussian` 高斯分布（一元与多元的密度）
2. `L08:gaussian_linear_transform` 高斯的线性变换与求和仍为高斯
3. `L08:gaussian_sampling` 从 N(0,I) 采样构造 N(μ,Σ) 的样本
4. `L04:cholesky` Cholesky 分解 A = L Lᵀ（对称正定）

综合题钩子：
- 从 N(0,I) 生成 N(μ,Σ)：写出 A、验证 AAᵀ=Σ，并用 Cholesky 求 A。
- 证明 y=Ax+μ 的均值与协方差（L08 仿射变换公式），再与 L04 的特征分解解释「旋转-拉伸-旋转」。
- 反例题：A 不满秩时，生成分布的支撑集是什么？此时 Σ 还正定吗？

**推荐组合** `L04:cholesky` Cholesky 分解 A = L Lᵀ（对称正定） × `L08:gaussian_sampling` 从 N(0,I) 采样构造 N(μ,Σ) 的样本

给正定协方差和一个非对角的 Cholesky 因子，审核分别使用 Lz 和 Lᵀz 的两种实现，提交可用实现及其输出协方差。Cholesky 给出 LLᵀ=Σ，标准正态经线性变换后的协方差决定该用哪个因子。

### 凸性主线：凸集/凸函数 → 二次规划 → 谱判据（`convexity_chain`）

**目标**：用 Hessian 的谱判据判断凸性，并区分凸二次规划与讲义使用 Q⁻¹ 的对偶推导。

路径：
1. `L07:convex_set` 凸集（任意两点连线仍在集合内）
2. `L07:convex_function` 凸函数（定义 + 一阶/二阶判据）
3. `L07:quadratic_programming` 二次规划（凸二次目标 + 仿射约束）
4. `L04:spd_positive_eigenvalues` 对称正定矩阵的特征值全为正实数
5. `L04:spectral_theorem` 谱定理（实对称矩阵有标准正交特征基，特征值全实）

综合题钩子：
- 用 Q=diag(1,0) 区分全空间上的凸性、严格凸性和可逆性；对称 Hessian 半正定等价于特征值均非负。
- 反例题：给一个局部最优不唯一的非凸函数，说明「凸 ⇒ 局部即全局」不能反推。
- 在 Q 半正定的前提下，用特征值解释 Q 何时可逆；若 Q 奇异，说明为什么讲义含 Q⁻¹ 的化简不能直接使用。

**推荐组合** `L04:spectral_theorem` 谱定理（实对称矩阵有标准正交特征基，特征值全实） × `L07:convex_function` 凸函数（定义 + 一阶/二阶判据）

审核 AI 把零特征值判作非凸的说法，要求学生给具体二次函数并用谱与 Hessian 判据解释凸性。由对称 Hessian 的特征值判断半正定，再据此判断二次目标是否凸。

### 距离主线：范数 → 距离 → 度量 → Wasserstein（`distance_chain`）

**目标**：对照三条度量公理，检查 KL、JS、Wasserstein 谁才算「距离」，并回到 L03 的最近点。

路径：
1. `L02:norm` 范数及其三条公理
2. `L02:distance` 距离 d(x,y) = ‖x−y‖
3. `L02:metric` 度量（metric）的三条公理
4. `L09:wasserstein_distance` Wasserstein 距离（最优传输）

综合题钩子：
- 判断四个量（ℓ1 距离、KL、JS、Wasserstein）哪些是度量，逐条对照正定/对称/三角不等式。
- 两个无交集的分布：算 KL、JS、W₁，解释为什么只有 W₁ 还能给出有意义的梯度。
- 把离散 W₁ 写成线性规划（连到 L07 的 LP），说明「搬土」的约束是什么。

**推荐组合** `L02:metric` 度量（metric）的三条公理 × `L09:wasserstein_distance` Wasserstein 距离（最优传输）

给一维有限支撑的分布和一个候选距离规则，让学生核对运输代价并检验候选规则是否违反选定的度量公理。用具体分布上的运输代价检验一个候选距离规则，再用度量公理解释判定。

### 仿射主线：子空间 → 仿射子空间 → 仿射投影 → 最近点（`affine_chain`）

**目标**：解释「平移」为什么破坏子空间结构、又如何通过「先减 x₀ 再投回」被救回来。

路径：
1. `L01:subspace` 向量子空间（U ⊆ V 且继承运算）
2. `L01:affine_space` 仿射子空间 L = x₀ + U
3. `L03:affine_projection` 投影到仿射空间（先平移、再投回）
4. `L03:least_squares` 最近的元素：残差与 U 正交

综合题钩子：
- 仿射子空间上的最近点：证明 π_L(y)=x₀+π_U(y−x₀)，并说明 x₀ 的几何作用。
- 反例题：x₀∉U 时 L 不是子空间，但 L 上的最近点仍唯一——为什么？
- 把 y=Wx+b 看成仿射映射：b 平移会改变方向空间吗？连到 L01 的仿射映射定义。

**推荐组合** `L01:affine_space` 仿射子空间 L = x₀ + U × `L03:affine_projection` 投影到仿射空间（先平移、再投回）

给一条不经过原点的仿射直线和待修正向量，让学生提交最近点，并验证它满足仿射约束和残差正交。用仿射空间的基点和方向把问题移到线性子空间，再平移回原坐标。

## 跨讲边（按类型）

### 前置（prerequisite，14 条）

| from | to | 为什么 | 锚点 |
|---|---|---|---|
| `L01:vector_space` 向量空间（两种运算 + 分配律） | `L02:norm` 范数及其三条公理 | 范数定义在向量空间 V 上；没有 V、加法与数乘，就谈不上「长度」。 | `l01-p02`、`l02-p01` |
| `L01:vector_space` 向量空间（两种运算 + 分配律） | `L02:inner_product` 内积（双线性 + 对称 + 正定） | 内积是 V×V→ℝ 的映射，双线性/对称/正定三条都以向量空间运算为前提。 | `l01-p02`、`l02-p02` |
| `L02:orthogonality` 正交与标准正交 | `L03:orthogonal_projection` 正交投影（幂等 + 对称） | 正交投影要求投影矩阵对称（Pᵀ=P），对称性的来源正是内积的正交关系。 | `l02-p07`、`l03-p02` |
| `L01:basis` 基（最小生成集 = 线性无关 + 张成） | `L03:projection_matrix` 投影矩阵 P = B(BᵀB)⁻¹Bᵀ | B 的列取 U 的一组基（列满秩），(BᵀB)⁻¹ 才存在，投影矩阵才写得出来。 | `l01-p03`、`l03-p02` |
| `L01:subspace` 向量子空间（U ⊆ V 且继承运算） | `L03:projection` 投影的定义（π² = π，幂等） | 投影定义为 V→U 的线性映射，U 必须是 V 的子空间（否则 π²=π 都说不清）。 | `l01-p02`、`l03-p01` |
| `L02:orthogonal_matrix` 正交矩阵（AᵀA = AAᵀ = I，保持长度） | `L04:spectral_theorem` 谱定理（实对称矩阵有标准正交特征基，特征值全实） | 谱定理说对称矩阵有标准正交特征基；「标准正交」的性质在 L02 的正交矩阵里先讲透。 | `l02-p07`、`l04-p04` |
| `L02:positive_definite_matrix` 对称正定矩阵与半正定 | `L04:spd_positive_eigenvalues` 对称正定矩阵的特征值全为正实数 | L04 的 Theorem 4 把「正定」翻译成「特征值全正」，前提是 L02 的正定矩阵定义。 | `l02-p03`、`l04-p04` |
| `L01:rank` 秩与满秩（三种情形：换坐标/上采样/下采样） | `L04:svd` 奇异值分解 A = U Σ Vᵀ（任意矩阵） | rank(A)=r 决定非零奇异值个数、Σ 的有效块大小；SVD 是「任意矩阵」版本。 | `l01-p04`、`l04-p05` |
| `L01:kernel_image` 核（null space）与像（column space） | `L04:svd` 奇异值分解 A = U Σ Vᵀ（任意矩阵） | SVD 的零空间由 v_{r+1..n} 张成（rank-nullity 的另一半）；不懂 kernel 与秩就看不出 Σ 后面的零块。 | `l01-p07`、`l04-p05` |
| `L05:gradient_shapes` 梯度的形状规则（行/列向量与 Jacobian 的维度） | `L06:backprop_recursion` 误差项的递归：δ⁽ℓ⁾ = f′ ⊙ (W⁽ℓ⁺¹⁾ δ⁽ℓ⁺¹⁾) | δ 的递归是 1×M 与 M×M 相乘；形状规则（行/列/维度）先讲清才不会写反。 | `l05-p03`、`l06-p03` |
| `L01:linear_mapping` 线性映射 φ(λx+ψy)=λφ(x)+ψφ(y) | `L08:affine_transform` 仿射变换 y = Ax + b 下的均值与协方差 | y=Ax+b 的均值/协方差传播公式，前提是线性映射与矩阵乘法的性质。 | `l01-p04`、`l08-p06` |
| `L08:independence` 统计独立 p(x,y) = p(x)p(y) | `L09:mutual_information` 互信息 I(X;Y)（给定一个后另一个的不确定性下降量） | 互信息是联合分布相对于边缘分布乘积的 KL 散度，因此为 0 当且仅当独立。联合高斯是零协方差推出独立的条件之一。 | `l08-p07`、`l09-p02` |
| `L01:mv_product_columns` 矩阵-向量乘 = 列的线性组合（列空间视角） | `L08:affine_transform` 仿射变换 y = Ax + b 下的均值与协方差 | y=Ax 按列看是「A 的列向量的线性组合」，这是理解协方差传播 AΣAᵀ 的矩阵视角。 | `l01-p04`、`l08-p06` |
| `L04:spd_positive_eigenvalues` 对称正定矩阵的特征值全为正实数 | `L07:quadratic_programming` 二次规划（凸二次目标 + 仿射约束） | 对称 Q 半正定即可使二次目标凸；讲义用 Q⁻¹ 化简对偶时取 Q 正定，即特征值全正，从而保证可逆。 | `l04-p04`、`l07-p09` |

### 应用（application，34 条）

| from | to | 为什么 | 锚点 |
|---|---|---|---|
| `L02:inner_product` 内积（双线性 + 对称 + 正定） | `L03:least_squares` 最近的元素：残差与 U 正交 | 「最近点」的判据 ⟨x−π_U(x),b⟩=0 就是直接拿内积写的正交条件。 | `l02-p02`、`l03-p01` |
| `L02:orthogonality` 正交与标准正交 | `L03:least_squares` 最近的元素：残差与 U 正交 | 残差与整个 U 正交，是「正交」概念从两个向量推广到向量与子空间。 | `l02-p07`、`l03-p01` |
| `L01:affine_space` 仿射子空间 L = x₀ + U | `L03:affine_projection` 投影到仿射空间（先平移、再投回） | π_L(x)=x₀+π_U(x−x₀) 正是把 L=x₀+U 拆成「支撑点 + 方向空间」后分别处理。 | `l01-p07`、`l03-p04` |
| `L02:distance` 距离 d(x,y) = ‖x−y‖ | `L03:least_squares` 最近的元素：残差与 U 正交 | 「最靠近」就是让 d(x,U)=‖x−π_U(x)‖ 最小——距离概念直接给出目标函数。 | `l02-p05`、`l03-p01` |
| `L03:gram_schmidt` Gram–Schmidt 正交化 | `L02:orthogonality` 正交与标准正交 | Gram–Schmidt 的输出就是标准正交基，是「正交」从判定变成构造。 | `l03-p03`、`l02-p07` |
| `L02:inner_product_matrix` 内积的矩阵表示 x̂ᵀAŷ（Gram 矩阵） | `L03:projection_matrix` 投影矩阵 P = B(BᵀB)⁻¹Bᵀ | 投影矩阵里的 BᵀB 就是基 B 下的内积矩阵（Gram 矩阵）；判「可逆」用的正是它的正定性。 | `l02-p03`、`l03-p02` |
| `L08:bayes_theorem` 贝叶斯定理（先验、似然、后验、证据） | `L09:conditional_entropy` 条件熵 H(X|Y) = H(X,Y) − H(Y) | 条件熵的推导把 p(x|y) 写成 p(x,y)/p(y)，正是贝叶斯公式里的后验/证据之比。 | `l08-p01`、`l09-p02` |
| `L02:positive_definite_matrix` 对称正定矩阵与半正定 | `L04:cholesky` Cholesky 分解 A = L Lᵀ（对称正定） | Cholesky 只对对称正定矩阵存在；L04 补充材料直接把 A=LLᵀ 建在这个条件上。 | `l02-p03`、`l04s2-p03` |
| `L01:basis_change` 基变换（Â = T⁻¹AφS；相似是 S⁻¹AφS） | `L04:diagonalizable` 可对角化（相似于对角阵） | A=PDP⁻¹ 就是换到特征基下的矩阵表示，正是 L01 的基变换 S⁻¹AS 取 S=P。 | `l01-p06`、`l04-p05` |
| `L03:rank_ata` rank(AᵀA) = rank(A)（用零空间相等证明） | `L04:svd_construction` 构造 SVD：V、Σ、U 怎么来 | 构造 SVD 要先算 AᵀA；rank(AᵀA)=rank(A) 保证 AᵀA 的特征分解与 A 的秩一致。 | `l03-p02`、`l04-p06` |
| `L06:outer_product` 外积 a ⊗ b = a bᵀ | `L04:svd` 奇异值分解 A = U Σ Vᵀ（任意矩阵） | SVD 可写成外积和 A=Σσᵢuᵢvᵢᵀ；L06 的外积 a⊗b=abᵀ 是这个写法的零件。 | `l06-p04`、`l04s2-p01` |
| `L04:det_trace` 行列式与迹（含 2×2、3×3 计算） | `L08:gaussian` 高斯分布（一元与多元的密度） | 多元高斯的归一化常数含 det(Σ)^(-1/2)：行列式在这里度量「协方差张成的体积」。 | `l04-p02`、`l08-p08` |
| `L02:angle` 夹角（cosθ = ⟨x,y⟩/(‖x‖‖y‖)） | `L03:rotation` 旋转矩阵（R(θ)，保距保角，n≥3 不可交换） | 「旋转保角」这句话要先有 L02 用内积定义的夹角，才能说清它保的是什么。 | `l02-p07`、`l03-p05` |
| `L05:partial_derivative` 偏导数（只对一个变量求导，其余固定） | `L06:dz_dw` ∂z/∂W_ij：只在第 i 个位置是 a_j（其余为 0） | ∂z/∂W_ij 就是一个偏导数：固定其余元素、只对一个权重求导。 | `l05-p02`、`l06-p02` |
| `L05:chain_rule_partial` 多元链式法则（梯度 × Jacobian） | `L06:backprop_chain` 逐元素链式法则：∂L/∂W_ij = ∂z/∂W_ij · ∂L/∂z | 反向传播是把多元链式法则逐元素地用到网络上，得到 ∂L/∂W_ij=∂z/∂W_ij·∂L/∂z。 | `l05-p03`、`l06-p02` |
| `L05:chain_rule_partial` 多元链式法则（梯度 × Jacobian） | `L06:autodiff` 自动微分：在计算图上反向传播 | 自动微分就是链式法则在计算图上的系统实现（多路径相乘再相加）。 | `l05-p03`、`l06-p05` |
| `L05:matrix_gradient` 矩阵求导：结果按 (m×n)×(p×q) 张量理解 | `L06:dz_dw` ∂z/∂W_ij：只在第 i 个位置是 a_j（其余为 0） | ∂z/∂W 是矩阵对矩阵的导数（4 维张量），L05 的矩阵求导给出它的严格形式。 | `l05-p05`、`l06-p02` |
| `L05:gradient` 梯度 ∇f（偏导排成的行向量） | `L06:error_term` 误差项 δ⁽ℓ⁾ = ∂L/∂z⁽ℓ⁾ | 误差项 δ=∂L/∂z 就是把梯度概念用到「中间变量 z」上。 | `l05-p02`、`l06-p03` |
| `L05:gradient` 梯度 ∇f（偏导排成的行向量） | `L07:gradient_descent` 梯度下降：x_{t+1} = x_t − γ ∇f(x_t) | 梯度给出最速上升方向，取负就是下降方向——L07 的迭代式就建在它上面。 | `l05-p02`、`l07-p01` |
| `L05:linear_approximation` 一阶泰勒 = 线性近似 f(x₀) + ∇f(x₀)(x − x₀) | `L07:gradient_direction` 梯度方向垂直于等值线 | 一阶泰勒 f(x₀)+∇f(x₀)(x−x₀) 说明梯度方向就是局部最陡方向。 | `l05-p06`、`l07-p01` |
| `L05:gradient_computation` 求梯度：逐个偏导再排成行向量 | `L07:gd_example_quadratic` 算例：二次型上的两步梯度下降 | L07 的二次型算例直接复用 L05 的「逐个偏导再排成行向量」。 | `l05-p03`、`l07-p03` |
| `L06:weight_gradient` 权重梯度 ∂L/∂W = δ aᵀ（外积） | `L07:gradient_descent` 梯度下降：x_{t+1} = x_t − γ ∇f(x_t) | 更新 W←W−γ∂L/∂W 需要 ∂L/∂W=δaᵀ；L07 只讲「怎么走」，梯度由 L06 给出。 | `l06-p04`、`l07-p01` |
| `L06:vanishing_gradient` 梯度消失 / 爆炸（连乘 f′ 的后果） | `L07:step_size` 步长配置（自适应：变差回退、变好试探增大） | 梯度趋 0/∞ 时固定步长失效，才需要自适应步长、clipping 等策略。 | `l06-p05`、`l07-p02` |
| `L06:training_procedure` 反向传播训练五步 | `L07:sgd` 随机梯度下降（mini-batch 经验损失近似期望损失） | 训练五步里的「取样本」在 L07 变成 mini-batch：用经验损失近似全量梯度。 | `l06-p04`、`l07-p03` |
| `L05:optimization_goal` 训练 = 搜索使损失最小的参数（为什么要梯度） | `L07:optimization_setup` 优化问题的设定（可微、最小化、min f(x)） | L05 结尾把训练化归为「搜索方向」，L07 把它正式写成 min f(x) 的优化问题。 | `l05-p01`、`l07-p01` |
| `L08:expectation` 期望 E[g(x)]（连续积分 / 离散加权和） | `L09:entropy` 熵 H(X) = E[−log p(x)] | 熵就是自信息的期望 H(X)=E[−log p(x)]；没有期望的定义就写不出这个平均。 | `l08-p03`、`l09-p01` |
| `L08:product_rule` 乘积法则 p(x,y) = p(y|x)p(x) | `L09:joint_entropy` 联合熵 H(X,Y) | 联合熵/条件熵都作用在联合分布 p(x,y) 上，而联合分布由乘积法则构造。 | `l08-p01`、`l09-p02` |
| `L09:kl_divergence` KL 散度 KL(p,q) = H(p,q) − H(p) | `L07:optimization_setup` 优化问题的设定（可微、最小化、min f(x)） | 训练概率模型的目标就是最小化 KL（或等价的交叉熵），是 L07 优化目标的具体化。 | `l09-p02`、`l07-p01` |
| `L09:cross_entropy` 交叉熵 H(p,q) = −Σ p log q | `L07:gradient_descent` 梯度下降：x_{t+1} = x_t − γ ∇f(x_t) | 交叉熵损失要对参数求梯度再下降；L09 给目标，L07 给更新方式。 | `l09-p02`、`l07-p01` |
| `L04:eigendecomposition` 特征分解 A = P D P⁻¹（对称时 A = P D Pᵀ） | `L08:gaussian_linear_transform` 高斯的线性变换与求和仍为高斯 | 高斯的线性变换协方差是 AΣAᵀ；与特征分解的「旋转-拉伸-旋转」是同一套矩阵几何。 | `l04-p05`、`l08-p09` |
| `L04:cholesky` Cholesky 分解 A = L Lᵀ（对称正定） | `L08:gaussian_sampling` 从 N(0,I) 采样构造 N(μ,Σ) 的样本 | 从 N(0,I) 到 N(μ,Σ) 需要 A 满足 AAᵀ=Σ，Cholesky 的 L（LLᵀ=Σ）直接给出这个 A。 | `l04s2-p03`、`l08-p09` |
| `L04:spectral_theorem` 谱定理（实对称矩阵有标准正交特征基，特征值全实） | `L07:convex_function` 凸函数（定义 + 一阶/二阶判据） | 凸性的二阶判据是「Hessian 半正定」，对称矩阵的半正定/特征值判据来自谱定理。 | `l04-p04`、`l07-p06` |
| `L02:metric` 度量（metric）的三条公理 | `L09:wasserstein_distance` Wasserstein 距离（最优传输） | Wasserstein 是真正满足度量三公理的距离；L02 的度量定义是检验它的标尺。 | `l02-p07`、`l09-p04` |
| `L01:affine_mapping` 仿射映射 φ(x) = a + φ(x)（线性 + 平移） | `L04:matrix_effect` 矩阵对输入-输出关系的影响（为什么要做分解） | L04 开场问「W 怎样影响 y=Wx+b 的输入输出关系」，正是 L01 仿射映射的继续。 | `l01-p08`、`l04-p01` |

### 推广（generalization，2 条）

| from | to | 为什么 | 锚点 |
|---|---|---|---|
| `L02:norm` 范数及其三条公理 | `L04:spectral_norm` 谱范数 ‖A‖₂（最大拉伸倍数） | 向量范数推广到矩阵：谱范数是「最大拉伸倍数」，即算子范数。 | `l02-p01`、`l04s2-p01` |
| `L01:linear_mapping` 线性映射 φ(λx+ψy)=λφ(x)+ψφ(y) | `L05:jacobian` 向量值函数的梯度 = Jacobian（m × n） | Jacobian 是 f:ℝⁿ→ℝᵐ 在每点的最佳线性逼近，就是 L01 线性映射的矩阵表示。 | `l01-p04`、`l05-p04` |

### 特例（special_case，1 条）

| from | to | 为什么 | 锚点 |
|---|---|---|---|
| `L03:rotation` 旋转矩阵（R(θ)，保距保角，n≥3 不可交换） | `L02:orthogonal_matrix` 正交矩阵（AᵀA = AAᵀ = I，保持长度） | 旋转矩阵满足 RᵀR=I、保持长度与夹角，是正交矩阵的典型特例。 | `l03-p04`、`l02-p07` |

### 对照（contrast，2 条）

| from | to | 为什么 | 锚点 |
|---|---|---|---|
| `L01:rank` 秩与满秩（三种情形：换坐标/上采样/下采样） | `L04:defective_matrix` 缺陷矩阵（不足 n 个线性无关特征向量） | 满秩与无缺陷互不蕴含——L04 补充页专门澄清，复习时必须成对出现。 | `l01-p04`、`l04s1-p01` |
| `L09:js_divergence` JS 散度（对称化，但有 log2 平台） | `L02:metric` 度量（metric）的三条公理 | JS 对称了但仍不满足三角不等式，所以不是度量；与 L02 的三公理对照最清楚。 | `l09-p03`、`l02-p07` |

### 类比（analogy，4 条）

| from | to | 为什么 | 锚点 |
|---|---|---|---|
| `L03:projection_matrix` 投影矩阵 P = B(BᵀB)⁻¹Bᵀ | `L04:low_rank_approximation` 低秩近似 Â(k) = Σᵢ₌₁ᵏ σᵢ uᵢ vᵢᵀ | 固定前 k 个左奇异向量 Uₖ 后，逐列使用正交投影 UₖUₖᵀ 得到截断 SVD；秩 ≤ k 的矩阵集合一般不是线性子空间。 | `l03-p02`、`l04s2-p01` |
| `L02:function_inner_product` 函数内积（积分形式） | `L08:expectation` 期望 E[g(x)]（连续积分 / 离散加权和） | E[g(X)]=∫g(x)p(x)dx 与函数内积 ∫u(x)v(x)dx 同形：期望是「以 p 为权」的积分。 | `l02-p08`、`l08-p03` |
| `L04:svd` 奇异值分解 A = U Σ Vᵀ（任意矩阵） | `L08:affine_transform` 仿射变换 y = Ax + b 下的均值与协方差 | SVD 把矩阵写成「旋转-拉伸-旋转」，仿射变换 y=Ax+b 的均值/协方差传播正是沿这条链算。 | `l04-p05`、`l08-p06` |
| `L02:inner_product` 内积（双线性 + 对称 + 正定） | `L08:covariance` 协方差 Cov[x,y] = E[xyᵀ] − E[x]E[y]ᵀ | 协方差 Cov[x,y]=E[xyᵀ]−E[x]E[y]ᵀ 可看成随机变量空间上的内积（去掉均值后）。 | `l02-p02`、`l08-p05` |

## 讲对覆盖

| 讲对 | 边数 |
|---|---|
| L02–L03 | 8 |
| L05–L06 | 6 |
| L01–L04 | 5 |
| L02–L04 | 4 |
| L04–L08 | 4 |
| L05–L07 | 4 |
| L08–L09 | 4 |
| L01–L03 | 3 |
| L06–L07 | 3 |
| L01–L02 | 2 |
| L01–L08 | 2 |
| L02–L08 | 2 |
| L02–L09 | 2 |
| L03–L04 | 2 |
| L04–L07 | 2 |
| L07–L09 | 2 |
| L01–L05 | 1 |
| L04–L06 | 1 |

