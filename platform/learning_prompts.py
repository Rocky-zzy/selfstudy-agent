"""Short teaching prompts, keyed by graph node and observable action. No contents from a submission."""

# These prompts are visible to students. Do not paste reference solutions or private rubric rules.
ACTION_HINTS = {
    "model": ("先用一句话说清目标，再写出它对应的变量和限制。", "State the goal in words. Which variables and constraints express it?"),
    "represent": ("把同一对象换一种写法。两种写法中哪些量一一对应？", "Write the same object another way. Which terms correspond?"),
    "order": ("从最先作用的运算写起，标出每一步输入和输出的维数。", "Start with the first operation. Mark its input and output dimensions, then follow the next one."),
    "meaning": ("把结果放回题目的情境，它说明了什么？", "Read the result in context. What does it tell you about the original question?"),
    "condition": ("写下所用结论的前提。题目中的哪条信息保证了它？", "State the assumption behind your step. Which given fact guarantees it?"),
    "scope": ("圈出结论所指的范围。你的论证覆盖了其中哪些情形？", "What cases does the claim cover? Which ones does your argument cover?"),
    "logic": ("分别写出前提和结论。你用的是哪个方向的推论？", "Write the premise and conclusion separately. Which direction did you use?"),
    "verify": ("换一种算法或代回原条件，找到两种结果最早出现差异的地方。", "Try another route or substitute back. Where do the two results first differ?"),
    "counter": ("逐项核对例子满足全部前提，再指出结论在哪一步失效。", "Check every assumption on your example. Exactly where does the conclusion fail?"),
    "audit": ("从第一步开始，给每一步写出依据。哪一步缺了条件？", "Check each step in order. Which one needs an extra assumption?"),
    "choose": ("写出题目的目标，再用这个目标比较两种可行方法。", "State the objective. How do two possible methods compare against it?"),
    "compare": ("固定其他量，只改变一个条件。比较结果会怎样变化？", "Hold the other quantities fixed. How does changing one condition affect the comparison?"),
}

HINTS = {
    ("kernel_image", "represent"): (
        "取两个解，看看它们的差被映到哪里。再从一个解出发描述其余所有解。",
        "Subtract two solutions. Where does their difference go? Use one solution to describe the rest."),
    ("subspace", "condition"): (
        "把零向量代回原方程。右端换成零以后，原像会有什么不同？",
        "Substitute the zero vector. What changes in the preimage when the right-hand side is zero?"),
    ("rank", "logic"): (
        "先数核里有几个自由方向。一条相容的线性约束最多能消掉几个？",
        "Count the free directions in the kernel. How many can one consistent linear constraint eliminate?"),
    ("rank", "scope"): (
        "把新增约束放进系数矩阵，再分别检查秩和相容性。",
        "Add the constraints to the matrix. Check rank and consistency separately."),
    ("linear_mapping", "condition"): (
        "先算零向量的像，再核对加法和数乘。哪一步用到了平移项？",
        "Find the image of zero, then check addition and scaling. Where does the translation enter?"),
    ("affine_space", "condition"): (
        "检查平移量是否属于原子空间。平移后的集合还经过原点吗？",
        "Does the shift belong to the original subspace? Does the shifted set still contain the origin?"),
    ("affine_mapping", "counter"): (
        "试一个非零的平移。选最简单的输入，核对你要反驳的等式两边。",
        "Try a nonzero shift and a simple input. Compare the two sides of the proposed identity."),
    ("affine_mapping", "meaning"): (
        "分别变换两个点，再相减。平移项在差向量里还留下什么？",
        "Transform two points, then subtract. What remains of the translation?"),
    ("basis_change", "order"): (
        "给每个矩阵标出输入基和输出基。从最右边的坐标向量开始走一遍。",
        "Write the input and output bases beside each matrix. Start with the coordinate vector on the right."),
    ("basis_change", "verify"): (
        "用同一个向量走两条路径。比较之前，先把两边写到同一组基下。",
        "Take the same vector along both routes. Express both outputs in the same basis before comparing."),
    ("basis_change", "condition"): (
        "相似变换里哪一个矩阵需要可逆？核对定义域和值域的换基是否相同。",
        "Which matrix must be invertible for similarity? Check whether the two basis changes coincide."),
    ("distance", "counter"): (
        "取一对点，比较变换前后的距离。它们满足待检验命题的全部条件吗？",
        "Compare a pair of distances before and after the map. Does your example satisfy every hypothesis?"),
    ("distance", "logic"): (
        "把“这对点距离相等”和“任意两点距离相等”各写一行，检查推理方向。",
        "Separate one distance equality from preservation for every pair. Which implication follows?"),
    ("orthogonal_matrix", "condition"): (
        "用任意差向量展开变换后的长度平方。中间出现的矩阵要满足什么条件？",
        "Expand the squared length of a transformed difference. What condition must the middle matrix satisfy?"),
    ("orthogonal_matrix", "scope"): (
        "把数值例子换成任意差向量，检查哪一步能对所有点对成立。",
        "Replace the numerical example with an arbitrary difference. Which step applies to every pair?"),
    ("linear_independence", "meaning"): (
        "把输入向量减去已保留的投影。剩下的部分还能提供新方向吗？",
        "Subtract the projection onto the retained directions. Does the remainder add a new direction?"),
    ("linear_independence", "verify"): (
        "把新约束同已有约束并排，检查系数行的秩是否真的增加。",
        "Put the new constraint beside the old ones. Does the row rank actually increase?"),
    ("positive_definite_matrix", "condition"): (
        "把正定所需的范围与题目允许的参数范围分开写，再核对你的选择。",
        "Separate the range for positive definiteness from the allowed parameter range. Check your choice against both."),
    ("positive_definite_matrix", "counter"): (
        "试着找一个非零方向，让二次型取到零。哪个范数条件会受影响？",
        "Look for a nonzero direction where the quadratic form vanishes. Which norm axiom would this affect?"),
    ("positive_definite_matrix", "logic"): (
        "把正定的定义写成带量词的句子。一个见证向量能支持哪种结论？",
        "Write the quantifier in the definition of positive definiteness. What can one witness establish?"),
    ("induced_norm", "compare"): (
        "两组误差保持不变，只算交叉项的变化。它怎样改变两项得分之差？",
        "Keep both errors fixed. How does the cross term change the difference between their scores?"),
    ("norm", "model"): (
        "把单位、尺度和误差方向放回评分场景，再解释交叉项的含义。",
        "Check the units, scales and error directions. What does the cross term mean in this setting?"),
    ("inner_product", "condition"): (
        "对照内积的各条公理。你的例子具体检验了哪一条？",
        "Which inner product axiom does your example test? Check it against the definition."),
    ("inner_product_matrix", "verify"): (
        "把同一个见证向量放到矩阵两侧，分两步算出二次型并核对符号。",
        "Use the same witness on both sides of the matrix. Evaluate the quadratic form in two steps and check its sign."),
    ("projection_matrix", "condition"): (
        "写出这条公式需要的矩阵条件，再检查题里的矩阵是否满足每一条。",
        "List the matrix conditions your projection formula needs. Check each one on the given matrix."),
    ("projection_matrix", "audit"): (
        "对每个基向量应用你的投影公式。它能把本来就在子空间里的向量原样保留吗？",
        "Apply your projector to the basis vectors. Does it fix every vector already in the subspace?"),
    ("orthogonal_projection", "scope"): (
        "任取子空间里的一个点 y。把 x − y 拆成两段，检查展开距离平方时的交叉项。",
        "Take any y in the subspace. Split x − y into two vectors and inspect the cross term in the squared distance."),
    ("orthogonal_projection", "represent"): (
        "先看矩阵各列张成什么空间，再解释你的例子投到了哪里。",
        "Find the span of the matrix columns. Where does the image of your example lie?"),
    ("gram_schmidt", "represent"): (
        "给每个向量标出减去了哪些投影，归一化前先检查剩余长度。",
        "Mark each projection you subtracted. Check the remaining length before normalising."),
    ("gram_schmidt", "verify"): (
        "只替换题目指定的向量。重新算它相对于已保留方向的残差，再看维数。",
        "Replace only the specified vector. Recompute its residual against the retained directions and check the dimension."),
    ("orthogonality", "meaning"): (
        "区分残差的长度与方向。检验它是否垂直时，应该和谁做内积？",
        "Separate the size of the residual from its direction. Which vectors should you take its dot product with?"),
    ("svd", "choose"): (
        "固定允许保留的秩，对比舍弃不同奇异方向时的误差。",
        "Fix the rank budget. Compare the error from discarding different singular directions."),
    ("eckart_young", "logic"): (
        "先写所有允许方案都满足的误差下界，再核对你的方案是否达到它。",
        "Write the error bound for every admissible approximation. Does your candidate attain it?"),
    ("low_rank_approximation", "choose"): (
        "把每增加一阶带来的误差变化与所需预算并排比较。",
        "Compare the error reduction from one extra rank with its cost."),
    ("spd_positive_eigenvalues", "condition"): (
        "分开检查“能作协方差”和“能作正定分解”各自对特征值的要求。",
        "Compare the eigenvalue conditions for a covariance matrix and a positive definite factorisation."),
    ("cholesky", "order"): (
        "写清哪一个因子是下三角。按你写的顺序乘回去，先核对左上角。",
        "Identify the lower triangular factor. Multiply in your stated order and check the top left entry first."),
    ("cholesky", "audit"): (
        "逐项追到第一个无法取实数平方根的地方。是乘法次序还是输入数据变了？",
        "Trace the first invalid square root. Check the order of multiplication and the input entries separately."),
    ("gradient", "represent"): (
        "把梯度和实际更新向量写在一起，核对符号和尺度。",
        "Write the gradient beside the actual update. Compare their signs and scales."),
    ("step_size", "choose"): (
        "对每个候选步长算一次真实目标值，再同一阶预测作比较。",
        "Evaluate the actual objective after each candidate step. Compare it with the linear prediction."),
    ("linear_approximation", "condition"): (
        "把步长缩小一半。重新比较一阶预测和实际变化，看近似在哪个范围可信。",
        "Halve the step. Compare the prediction with the actual change to see where the approximation is useful."),
    ("linear_approximation", "meaning"): (
        "把真实增量减去线性预测，观察剩余误差怎样随步长变化。",
        "Subtract the linear prediction from the actual change. How does the remainder scale with the step?"),
    ("chain_rule_partial", "order"): (
        "从输入增量出发，逐层标注增量的维数，检查雅可比矩阵的先后顺序。",
        "Start with the input perturbation. Track its dimension at each layer to check the Jacobian order."),
    ("jacobian", "audit"): (
        "选一个输入方向，分别经过各层和你的矩阵乘积，比较两个输出增量。",
        "Send one input direction through the layers and through your proposed product. Compare the output changes."),
    ("outer_product", "order"): (
        "先写出一个权重分量的偏导，再对照整块梯度的行数和列数。",
        "Differentiate one weight entry first. Compare the row and column indices with the full gradient."),
    ("weight_gradient", "audit"): (
        "把更新量的形状与权重矩阵逐维对齐。哪个因子的方向可能颠倒了？",
        "Match the update shape to the weight matrix dimension by dimension. Which factor might be transposed?"),
    ("weight_gradient", "verify"): (
        "只扰动一个权重，其余参数保持不变。用两侧的损失差去核对偏导。",
        "Perturb just one weight. Keep all others fixed and use the two losses to check that derivative."),
    ("training_procedure", "verify"): (
        "标清各个梯度用的是哪一版参数。完成同一步更新后，再比较损失。",
        "Mark the parameter version used for each gradient. Compare the losses after a simultaneous update."),
    ("backprop_recursion", "order"): (
        "从输出开始倒推一层，检查每个转置、逐项乘积和向量的维数。",
        "Trace one layer back from the output. Check every transpose, elementwise product and vector dimension."),
    ("vanishing_gradient", "compare"): (
        "每次只改一个传播因子，比较梯度幅度后再解释差异。",
        "Change one factor at a time. Compare the gradient magnitudes before explaining the difference."),
    ("vanishing_gradient", "condition"): (
        "把浅层的增益写成乘积。把结论推广到深层还需要哪些条件？",
        "Write the shallow gain as a product. What must remain true to extend the claim to deeper layers?"),
    ("vanishing_gradient", "meaning"): (
        "把每一层的增益和累积增益分开，看梯度大小由哪一个决定。",
        "Separate the gain of one layer from the cumulative gain. Which determines the final magnitude?"),
    ("lp_dual", "condition"): (
        "先标明原问题的优化方向和约束方向，再逐行核对对偶变量的符号与可行性。",
        "Mark the objective and inequality directions. Check the sign and feasibility of each dual variable."),
    ("weak_duality", "logic"): (
        "先核对两端的可行性，再问目标值相等能证明什么。",
        "Check feasibility on both sides before using equality of the objective values."),
    ("weak_duality", "verify"): (
        "把两组候选值代回全部约束，再分别算原目标值和对偶目标值。",
        "Substitute both candidates into all constraints, then evaluate the primal and dual objectives."),
    ("convex_function", "verify"): (
        "先求一般点的 Hessian，再代入选定的点，核对半正定判据。",
        "Derive the Hessian at a general point. Substitute the chosen point and check the semidefiniteness test."),
    ("convex_function", "counter"): (
        "选定点和方向后，算一次方向二阶导。它的符号能排除什么？",
        "Choose the point and direction. What can the sign of the second directional derivative rule out?"),
    ("convex_function", "scope"): (
        "把全局凸性、最小值和一步下降分开。一个点的 Hessian 能回答其中哪几件事？",
        "Separate global convexity, the minimum and descent after one step. Which can a Hessian at one point settle?"),
    ("covariance", "audit"): (
        "从中心化的定义展开协方差，找到第一处需要额外假设的等号。",
        "Expand covariance from its centred definition. Which equality first needs an extra assumption?"),
    ("covariance", "order"): (
        "从中心化向量的外积出发，检查线性变换和转置分别落在哪一侧。",
        "Start with the outer product of the centred vector. On which side does each transformation belong?"),
    ("independence", "audit"): (
        "圈出第一次用到独立性的地方，核对已知条件是否真的给出了独立性。",
        "Locate the first use of independence. Do the stated assumptions establish it?"),
    ("independence", "counter"): (
        "对同一个例子分别查协方差和联合概率。满足前提后，结论在哪儿失败？",
        "Check covariance and a joint probability in the same example. Where does the conclusion fail?"),
    ("independence", "logic"): (
        "把独立和不相关写在箭头两端。哪一个方向需要附加分布条件？",
        "Draw both arrows between independence and zero correlation. Which direction needs more assumptions?"),
    ("expectation", "represent"): (
        "把线性项和平移项分开取期望，再核对结果维数。",
        "Take expectations of the linear part and the shift separately. Check the output dimension."),
    ("affine_transform", "meaning"): (
        "把变换后的向量减去它的均值。平移项还会出现在协方差里吗？",
        "Subtract the transformed mean. Does the shift still appear in the covariance?"),
    ("gaussian_conditional", "condition"): (
        "先固定协方差块，只改变观测值。再单独考虑互协方差为零的情形。",
        "Hold the covariance blocks fixed and vary the observation. Then examine zero cross-covariance separately."),
    ("gaussian_conditional", "order"): (
        "按目标变量和已观测变量给协方差分块，核对修正项的维数和符号。",
        "Label the target and observed covariance blocks. Check the shape and sign of the correction term."),
    ("gaussian_conditional", "represent"): (
        "从观测值减去观测均值，再追踪这段偏差怎样作用到目标变量的条件均值。",
        "Centre the observation and trace how that deviation changes the conditional mean of the target."),
    ("cross_entropy", "compare"): (
        "把不同结果对应的损失各写一项。换一组真实权重，哪一项能改变排序？",
        "List the loss for each outcome. Which term can reverse the ranking when the true weights change?"),
    ("cross_entropy", "represent"): (
        "分别标出哪个分布给出权重、哪个分布进入对数，再检查有没有漏项。",
        "Identify which distribution supplies the weights and which goes inside the logarithm. Check every outcome."),
    ("kl_divergence", "compare"): (
        "固定两个分布，交换它们的位置。检查 KL 和 JS 各自会怎样变化。",
        "Swap the two distributions. Check how each of KL and JS responds."),
    ("kl_divergence", "condition"): (
        "逐个检查真实概率为正的结果。预测分布有没有给其中某项零概率？",
        "Check every event of positive true probability. Does the model assign zero to any of them?"),
    ("kl_divergence", "verify"): (
        "用同一个真实分布分别算交叉熵和熵，再用它们的差核对散度。",
        "Use the same true distribution for entropy and cross-entropy. Check the divergence against their difference."),
    ("js_divergence", "choose"): (
        "把分布的支撑集拉远，检查这个指标能否反映任务关心的距离。",
        "Move the supports farther apart. Does the measure track the distance that matters for this task?"),
    ("js_divergence", "meaning"): (
        "当支撑集不重叠时，写出各自概率与混合概率的比值。再改变间距。",
        "For disjoint supports, compare each probability with its mixture value. Then vary the separation."),
    ("wasserstein_distance", "choose"): (
        "比较移动相同概率质量到两个不同距离的代价。哪种度量反映这种差异？",
        "Compare the cost of moving equal mass over two distances. Which measure captures the difference?"),
    ("wasserstein_distance", "model"): (
        "先给出移动一个单位质量的代价，再说明它为何适合题目里的误差。",
        "Specify the cost of moving one unit of mass. How does that cost match the problem?"),
    ("entropy", "meaning"): (
        "单独处理零概率项，再问这个熵值反映了哪种不确定性。",
        "Handle the zero-probability terms separately. Which uncertainty does the entropy measure?"),
    ("entropy", "verify"): (
        "把真实分布换成只含一个可能结果的分布，逐项核对熵和损失。",
        "Try a true distribution with a single possible outcome. Check each entropy and loss term."),
    ("conditional_entropy", "represent"): (
        "把联合熵拆成两部分。核对被观察的变量写在条件符号的哪一侧。",
        "Split joint entropy into two terms. Which side of the conditioning bar holds the observed variable?"),
    ("mutual_information", "choose"): (
        "比较观察特征前后目标变量的不确定性，解释选择依据。",
        "Compare the uncertainty about the target before and after observing the feature. What guides your choice?"),
    ("mutual_information", "represent"): (
        "分别从两个变量出发写互信息。两个条件熵各自扣在哪一项上？",
        "Express mutual information from each variable’s perspective. Which conditional entropy is subtracted in each case?"),
    ("joint_entropy", "represent"): (
        "用同一张联合表，分别按格子和按边缘和取概率，核对两种熵的权重。",
        "Use the same joint table. Compare the probability weights from individual cells with those from the margins."),
}

# Separate examples, not additional attempts. Where the same node has unrelated uses,
# the (node, task) entry takes precedence over the shared example for the concept.
CHECKS = {
    "kernel_image": (
        ("若 Au = Av，向量 u − v 一定在 A 的核中吗？",
         "If Au = Av, must u − v lie in the kernel of A?"), True,
        ("A(u − v) = Au − Av = 0。",
         "A(u − v) = Au − Av = 0.")),
    "subspace": (
        ("平面里满足 x + y = 2 的点组成向量子空间吗？",
         "Do the points with x + y = 2 form a vector subspace of the plane?"), False,
        ("原点不满足方程，任何向量子空间都含有原点。",
         "The origin fails the equation. Every vector subspace contains the origin.")),
    "rank": (
        ("三个未知数的相容线性方程组，若系数矩阵的秩为 3，解唯一吗？",
         "A consistent linear system has three unknowns and rank three. Is the solution unique?"), True,
        ("核的维数为 3 − 3 = 0，两个解的差只能为零。",
         "The nullity is 3 − 3 = 0. Two solutions can only differ by zero.")),
    "linear_mapping": (
        ("一个实函数满足 f(0) = 0，就一定是线性映射吗？",
         "Does f(0) = 0 guarantee that a real function is linear?"), False,
        ("取 f(t) = t²。它过原点，却不保持数乘。",
         "Consider f(t) = t². It fixes zero but fails homogeneity.")),
    "affine_space": (
        ("把直线 y = 0 沿向量 (3, 0) 平移，结果仍是原来的子空间吗？",
         "Translate the line y = 0 by (3, 0). Is it still the same subspace?"), True,
        ("平移方向就在这条直线上，每个点仍能由另一个点平移得到。",
         "The shift lies on the line. Every point on the line is still reached.")),
    "affine_mapping": (
        ("把所有点都加上 (2, −1)，任意两点之差会改变吗？",
         "If every point moves by (2, −1), does the difference of a pair change?"), False,
        ("做差时两个相同的平移量相消。",
         "Subtracting the points cancels the identical shifts.")),
    "basis_change": (
        ("同一向量在两组不同的基下，坐标一定相同吗？",
         "Must a vector have identical coordinates in two different bases?"), False,
        ("把第一条基向量加倍，它原来对应的坐标就要减半。",
         "Doubling the first basis vector halves its coordinate.")),
    "distance": (
        ("把平面里的横坐标加倍，纵坐标不动。竖直线上两点距离不变，能证明变换保距吗？",
         "Double the horizontal coordinate. Vertical distances are unchanged. Does this prove that all distances are preserved?"), False,
        ("两个横坐标不同、纵坐标相同的点，距离会加倍。",
         "The distance between two distinct points on a horizontal line doubles.")),
    "orthogonal_matrix": (
        ("把 (x, y) 变成 (y, x)，任意两点的距离都保持吗？",
         "Does (x, y) ↦ (y, x) preserve every Euclidean distance?"), True,
        ("差向量的两个分量交换后，平方和不变。",
         "Swapping the components of a difference preserves the sum of squares.")),
    "linear_independence": (
        ("把 (1, 1) 加入已有 (1, 0) 和 (0, 1) 的向量组，张成空间的维数会增加吗？",
         "Add (1, 1) to (1, 0) and (0, 1). Does the span gain a dimension?"), False,
        ("新向量是已有两向量之和。",
         "The new vector is the sum of the original pair.")),
    "positive_definite_matrix": (
        ("实对称矩阵的所有对角元都大于零，就一定正定吗？",
         "Does a positive diagonal guarantee that a real symmetric matrix is positive definite?"), False,
        ("二阶全 1 矩阵在方向 (1, −1) 上的二次型为零。",
         "The 2 × 2 all-ones matrix has quadratic form zero along (1, −1).")),
    "induced_norm": (
        ("两个误差向量的欧氏长度相等，最大分量的绝对值一定相等吗？",
         "If two errors have the same Euclidean norm, must their largest absolute components match?"), False,
        ("(3, 4) 和 (0, 5) 长度都是 5，最大分量分别为 4 和 5。",
         "(3, 4) and (0, 5) have length five but largest components four and five.")),
    "norm": (
        ("要把两个方向相反的非零偏差视为同样严重，能用带符号的差值本身打分吗？",
         "If opposite errors must receive equal scores, can the signed difference itself be the score?"), False,
        ("差值会变号，绝对值保持对称。",
         "The difference changes sign. Its absolute value preserves the symmetry.")),
    "inner_product": (
        ("实向量空间上的内积允许非零向量与自身的内积为零吗？",
         "Can a nonzero vector have zero inner product with itself in a real inner product space?"), False,
        ("正定性要求每个非零向量与自身的内积严格为正。",
         "Positive definiteness requires a strictly positive value for each nonzero vector.")),
    "inner_product_matrix": (
        ("对实方阵 M，若存在非零 v 使 Mv = 0，能否据此排除 (u, w) ↦ uᵀMw 作为整个空间上的内积？",
         "If Mv = 0 for a nonzero v, can we rule out the form (u, w) ↦ uᵀMw as an inner product on the whole space?"), True,
        ("取两个输入都为 v，得到 vᵀMv = 0，违反正定性。",
         "Use v for both inputs. Then vᵀMv = 0 violates positive definiteness.")),
    "projection_matrix": (
        ("B 的两列互相垂直，长度分别为 1 和 2。BBᵀ 是到列空间的正交投影吗？",
         "The two columns of B are orthogonal with lengths 1 and 2. Is BBᵀ the orthogonal projector onto their span?"), False,
        ("BBᵀ 把第二列放大到原来的 4 倍。投影应当保持列空间中的每个向量不变。",
         "BBᵀ scales the second column by four. A projection must fix every vector in its range.")),
    "orthogonal_projection": (
        ("候选点有无穷多个。只比较两个不同候选点的距离，能证明 p 是最近点吗？",
         "There are infinitely many candidates. Can two distance comparisons alone prove that p is closest?"), False,
        ("还需要覆盖所有候选点的论证。试着从任意一个 y 出发。",
         "You still need an argument covering every candidate. Start with an arbitrary y.")),
    "gram_schmidt": (
        ("已保留 (1, 0)，再处理 (3, 0)。能把剩余部分归一化吗？",
         "After retaining (1, 0), process (3, 0). Can you normalise the residual?"), False,
        ("减去投影后得到零向量，它没有可以保留的新方向。",
         "Removing the projection leaves zero. There is no new direction to retain.")),
    "orthogonality": (
        ("两个非零向量的内积可以等于零吗？",
         "Can two nonzero vectors have a zero inner product?"), True,
        ("在通常的点积下，(1, 0) 与 (0, 1) 互相垂直。",
         "Under the usual dot product, (1, 0) and (0, 1) are perpendicular.")),
    "svd": (
        ("矩阵奇异值为 5 和 2。只保留一个奇异方向，按 Frobenius 范数衡量，保留 5 对应的方向更好吗？",
         "The singular values are 5 and 2. Keeping one direction, is retaining the one for 5 better in Frobenius norm?"), True,
        ("此时舍弃的分量范数为 2，另一种选择的误差为 5。",
         "The discarded term has norm 2. The other choice leaves error 5.")),
    "eckart_young": (
        ("某个秩一方案达到 3 的误差，只知道这个数就能证明 3 是最小误差吗？",
         "One rank-one approximation has error 3. Does that number alone prove optimality?"), False,
        ("它提供的是可达到的误差。还需要证明每个可行方案的误差都至少为 3。",
         "It gives an attainable error. You still need a lower bound of 3 for every feasible candidate.")),
    "low_rank_approximation": (
        ("允许秩从至多 2 放宽到至多 3，最小可能误差会变大吗？",
         "Can the minimum error increase if the allowed rank rises from at most two to at most three?"), False,
        ("原来的秩二方案仍然可选。",
         "Every previously feasible approximation remains available.")),
    "spd_positive_eigenvalues": (
        ("两个特征值分别为 2 和 0 的实对称矩阵可以作协方差矩阵吗？",
         "Can a real symmetric matrix with eigenvalues 2 and 0 be a covariance matrix?"), True,
        ("它是半正定的，零特征值可以对应一个没有波动的方向。",
         "It is positive semidefinite. A zero eigenvalue can represent a direction with no variation.")),
    "cholesky": (
        ("对任意下三角矩阵 L，都有 LLᵀ = LᵀL 吗？",
         "Is LLᵀ = LᵀL true for every lower triangular L?"), False,
        ("取对角元为 1、左下角为 2 的二阶矩阵。两个乘积的左上角分别是 1 和 5。",
         "Take a 2 × 2 unit lower triangular matrix with 2 below the diagonal. The top left entries are 1 and 5.")),
    "gradient": (
        ("可微函数在某点的梯度非零。沿负梯度的方向导数为负吗？",
         "At a point with a nonzero gradient, is the derivative in the negative gradient direction negative?"), True,
        ("梯度与其反向向量的内积严格为负。",
         "The dot product of the gradient with its negative is strictly negative.")),
    "step_size": (
        ("对 f(x) = x²，从 x = 1 沿负梯度走一步，步长为 2。目标值会下降吗？",
         "For f(x) = x² at x = 1, does a gradient descent step of size 2 lower the value?"), False,
        ("新位置为 1 − 2 × 2 = −3，函数值从 1 变成 9。",
         "The new point is 1 − 2 × 2 = −3. The value goes from 1 to 9.")),
    "linear_approximation": (
        ("对 f(x) = x²，在 1 处的一阶近似少掉 h²。步长减半，误差会变成原来的四分之一吗？",
         "For f(x) = x² at 1, the linearisation misses h². Does halving h reduce the error to a quarter?"), True,
        ("(h/2)² = h²/4。",
         "(h/2)² = h²/4.")),
    "chain_rule_partial": (
        ("若 f 把二维输入变成三维，g 把三维变成一维，列向量约定下 g∘f 的雅可比是 1 × 2 吗？",
         "If f maps two inputs to three outputs and g maps three to one, is the Jacobian of g∘f a 1 × 2 matrix for column vectors?"), True,
        ("矩阵形状依次为 (1 × 3)(3 × 2)，乘积为 1 × 2。",
         "The product has shape (1 × 3)(3 × 2), hence 1 × 2.")),
    "jacobian": (
        ("两个雅可比矩阵都是同阶方阵，交换乘法次序一定不影响结果吗？",
         "If two Jacobians are square and of the same size, can we always reverse their product?"), False,
        ("维数只保证两种乘法都有定义。先旋转 90° 再水平拉伸，通常与反过来不同。",
         "Both products exist. A quarter turn followed by a horizontal stretch generally differs from the reverse order.")),
    "outer_product": (
        ("u 和 v 是长度分别为 2 和 3 的列向量。uvᵀ 的形状是 2 × 3 吗？",
         "For column vectors u and v of lengths 2 and 3, is uvᵀ a 2 × 3 matrix?"), True,
        ("把 (2 × 1) 与 (1 × 3) 相乘即可。",
         "Multiply shapes (2 × 1) and (1 × 3).")),
    "weight_gradient": (
        ("核对某个权重的偏导时，同时改变两个权重的值，得到的差商一定只反映目标权重吗？",
         "If you perturb two weights at once, does the difference quotient isolate the first partial derivative?"), False,
        ("另一个权重也可能改变损失。只扰动目标权重才能隔离这项变化。",
         "The other weight may contribute to the loss change. Vary the target weight alone to isolate its effect.")),
    "training_procedure": (
        ("算第二个参数的梯度前，先用新值替换第一个参数，这还是同一点的同步更新吗？",
         "If you change the first parameter before differentiating the second, is this still a simultaneous update from a common point?"), False,
        ("第二次求导的参数点已经改变。",
         "The second derivative evaluation uses a different parameter point.")),
    "backprop_recursion": (
        ("层输出 y = Wx，W 为 3 × 2。用 Wᵀ 左乘长度为 3 的列梯度会得到长度为 2 的列梯度吗？",
         "For y = Wx with a 3 × 2 matrix W, does Wᵀ map a three-entry output gradient to a two-entry input gradient?"), True,
        ("Wᵀ 的维数为 2 × 3，输出恰好有两个分量。",
         "Wᵀ has shape 2 × 3, so the result has two entries.")),
    "vanishing_gradient": (
        ("每层标量增益交替取 2 和 1/2。只看某一层小于 1，能断定乘积趋于零吗？",
         "Scalar gains alternate between 2 and 1/2. Does one gain below 1 imply that the product tends to zero?"), False,
        ("每两层的累积增益为 1。",
         "The product for every pair is 1.")),
    "lp_dual": (
        ("最小化问题有一个可行解，目标值为 8。它为最优值提供上界吗？",
         "A feasible point for a minimisation problem has value 8. Is 8 an upper bound on the optimum?"), True,
        ("最优值不高于任何可行解的值。",
         "The minimum is at most the value of any feasible point.")),
    "weak_duality": (
        ("原问题和对偶问题各有一个可行解且目标值相等，弱对偶能证明双方最优吗？",
         "If primal and dual feasible solutions have equal objectives, does weak duality certify both as optimal?"), True,
        ("两端分别给出上界和下界，相等时已没有改进空间。",
         "The upper and lower bounds meet, leaving no room for improvement.")),
    "convex_function": (
        ("某二阶可微函数在原点的 Hessian 正定。凭这一点能断定它在整个平面上凸吗？",
         "A twice differentiable function has a positive definite Hessian at the origin. Does this alone prove convexity on the whole plane?"), False,
        ("例如 x² + y² − x⁴ 在原点的 Hessian 正定，在 x = 1 时沿 x 方向的二阶导为负。",
         "For x² + y² − x⁴ the Hessian is positive definite at zero, yet the second derivative in x is negative at x = 1.")),
    "covariance": (
        ("给随机变量 X 加上常数 5，会改变它与 Y 的协方差吗？",
         "Does adding a constant 5 to X change its covariance with Y?"), False,
        ("中心化后多出的常数抵消。",
         "Centring cancels the added constant.")),
    "independence": (
        ("X 等概率取 −1、0、1，令 Y = X²。它们协方差为零，由此能判定独立吗？",
         "Let X be uniform on −1, 0, 1 and Y = X². Their covariance is zero. Are they independent?"), False,
        ("知道 X = 0 时，Y 必为 0。无条件时 Y = 0 的概率只有 1/3。",
         "If X = 0 then Y = 0 with certainty. Its marginal probability is 1/3.")),
    "expectation": (
        ("X 和 Y 都有有限期望。即使它们相关，期望仍满足 E[X + Y] = E[X] + E[Y] 吗？",
         "X and Y have finite expectations. Does E[X + Y] = E[X] + E[Y] hold even if they are correlated?"), True,
        ("期望的线性性质不要求独立。",
         "Linearity of expectation requires no independence.")),
    "affine_transform": (
        ("对方差有限且非零的变量 X，令 Y = 2X + 3。Y 的方差是 X 的四倍吗？",
         "For X with finite positive variance, let Y = 2X + 3. Is the variance of Y four times that of X?"), True,
        ("中心化消掉常数项，剩余的尺度在方差中平方。",
         "Centring removes the constant. Variance squares the scale factor.")),
    "gaussian_conditional": (
        ("对固定的非退化联合高斯分布，若只改变观测值，条件协方差会随之改变吗？",
         "For a fixed nonsingular joint Gaussian, does changing only the observed value change the conditional covariance?"), False,
        ("条件协方差由协方差块决定，具体观测值进入的是条件均值。",
         "The covariance blocks determine the conditional covariance. The observed value enters the conditional mean.")),
    "cross_entropy": (
        ("真实分布给两个类别各一半权重。只用第一个类别的负对数预测概率，就能在一般情况下算出交叉熵吗？",
         "Both classes have true probability 1/2. Is the negative log probability of the first class alone generally equal to cross-entropy?"), False,
        ("两个类别的损失都要按各自权重计入。",
         "Both losses enter the weighted average.")),
    "kl_divergence": (
        ("离散分布 P 在某点给出正概率，Q 在同一点为零。KL(P ‖ Q) 能为有限值吗？",
         "For discrete distributions, P gives an event positive mass and Q gives it zero. Can KL(P ‖ Q) be finite?"), False,
        ("这一项的分母为零，正概率加权后仍然发散。",
         "The positive-mass term has zero in the denominator and diverges.")),
    "js_divergence": (
        ("两个点质量分别在 0 和 1。把第二个移到 10，等权 JS 散度保持不变吗？",
         "Two point masses lie at 0 and 1. If the second moves to 10, is the equally weighted JS divergence unchanged?"), True,
        ("两种情形下支撑集都不相交，混合分布在各点给出 1/2 的质量。",
         "The supports are disjoint in both cases. The mixture assigns mass 1/2 to each point.")),
    "wasserstein_distance": (
        ("在实线上按绝对距离计费，把单位质量从 2 移到 5，W₁ 为 3 吗？",
         "With absolute distance on the line, is W₁ between point masses at 2 and 5 equal to 3?"), True,
        ("全部质量都要移动 3 个单位，代价为 1 × 3。",
         "All mass must travel three units, at cost 1 × 3.")),
    "entropy": (
        ("一个离散变量始终取同一个值。它的熵为零吗？",
         "A discrete variable always takes the same value. Is its entropy zero?"), True,
        ("唯一正概率为 1，对应的对数为 0。",
         "The only positive probability is 1, whose logarithm is zero.")),
    "conditional_entropy": (
        ("若 Y 是离散变量 X 的确定函数，H(Y ∣ X) 为零吗？",
         "If Y is a deterministic function of discrete X, is H(Y given X) zero?"), True,
        ("给定 X 后，Y 的取值完全确定。",
         "Once X is known, Y is fixed.")),
    "mutual_information": (
        ("X 是公平硬币的正反面，Y 是它的完整副本。互信息为 1 比特吗？",
         "X is a fair coin flip and Y copies it exactly. Is their mutual information one bit?"), True,
        ("观察 Y 前有 1 比特不确定性，观察后降为零。",
         "One bit of uncertainty before observing Y drops to zero afterward.")),
    "joint_entropy": (
        ("两次独立的公平抛硬币，联合熵为 2 比特吗？",
         "Do two independent fair coin flips have joint entropy of two bits?"), True,
        ("四种结果等可能，每一种的概率为 1/4。",
         "There are four equally likely outcomes, each with probability 1/4.")),
    ("orthogonal_projection", "represent"): (
        ("若 P 的列都平行于 (1, 2)，Px 能否等于 (2, 1)？",
         "If every column of P is parallel to (1, 2), can Px equal (2, 1)?"), False,
        ("Px 是各列的线性组合，仍在 (1, 2) 张成的直线上。",
         "Px is a column combination and stays on the line spanned by (1, 2).")),
    ("projection_matrix", "condition"): (
        ("若 B 的两列完全相同，BᵀB 仍可逆吗？",
         "If B has two identical columns, can BᵀB still be invertible?"), False,
        ("这两列相减为零，BᵀB 也存在非零的核向量。",
         "Subtract the matching columns. The resulting null vector for B also belongs to the kernel of BᵀB.")),
    ("convex_function", "counter"): (
        ("若平面上的二阶连续可微函数在某点沿某个方向的二阶导数为负，能否排除全局凸性？",
         "A twice continuously differentiable function on the plane has a negative second directional derivative at one point. Does that rule out global convexity?"), True,
        ("沿这个方向取过该点的直线，限制后的单变量函数在该点的二阶导为负。",
         "Restrict the function to the line in that direction. The resulting one-variable function has negative second derivative there.")),
    ("positive_definite_matrix", "condition"): (
        ("对角元为 1 和 4 的二阶对角矩阵正定吗？",
         "Is the diagonal matrix with diagonal entries 1 and 4 positive definite?"), True,
        ("对任意非零 (x, y)，x² + 4y² 都严格大于零。",
         "For every nonzero (x, y), x² + 4y² is strictly positive.")),
    ("basis_change", "condition"): (
        ("把同一线性算子的输入和输出基同时换成另一组基，算子本身必须可逆吗？",
         "To change the basis on both sides of a linear operator, must the operator itself be invertible?"), False,
        ("可逆性要求落在换基矩阵上。零算子也能换基。",
         "The change of basis must be invertible. Even the zero operator admits a change of basis.")),
}
