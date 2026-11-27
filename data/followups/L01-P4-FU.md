# L01-P4-FU — 复合仿射映射中的距离责任

| 项 | 值 |
|---|---|
| Parent | L01-P4 — Does the affine map used for image registration change distances? |
| Relation | follow_up |
| Chapter | L01 |
| Format | Paper exam; no AI interaction; original question not shown |
| Expected time | 15 min |
| Points | 10 |
| Status | draft (teacher review required) |
| New nodes / theorems | none / none |
| Difficulty delta | +1 |

## Question (student paper)

**Follow-up to L01-P4.** A registration pipeline has two affine stages:
$$f_1(x)=Ax+b,\qquad
A=\begin{bmatrix}1&2\\0&1\end{bmatrix},\quad b=(0,1),$$
$$f_2(y)=A^{-1}(y-b).$$

(a) Show that $f_2\circ f_1$ is the identity map. Does the composite map preserve all distances? Justify.

(b) Give a pair of points whose distance is changed by $f_1$, and a pair of points whose distance is changed by $f_2$. Show the computations.

(c) A colleague says: "Because $f_2$ undoes $f_1$, both stages must preserve distances." Identify the error in this reasoning. State the exact condition for an affine map $g(y)=Cy+d$ to preserve all distances, and check $f_1$ and $f_2$ against it.

(d) Suppose both stages are required to preserve distances. What condition must $A$ satisfy? Is the given $A$ acceptable?

**Instructions.** Answer all four parts. A short proof or clear computation is acceptable; state exactly which part of an affine map controls distance.

## Answer key

(a)
$$f_2(f_1(x))=A^{-1}\big((Ax+b)-b\big)=x.$$
Thus $f_2\circ f_1$ is the identity, so the composite preserves every distance.

(b) For $f_1$, take $x=(0,0)$ and $y=(0,1)$:
$$f_1(x)=(0,1),\qquad f_1(y)=(2,2).$$
The original distance is $1$, while
$$\|(2,2)-(0,1)\|=\sqrt5\ne1.$$
So $f_1$ changes this distance.

For $f_2$, note
$$A^{-1}=\begin{bmatrix}1&-2\\0&1\end{bmatrix}.$$
Take the same two input points:
$$f_2(0,0)=A^{-1}(0,-1)=(2,-1),\qquad
f_2(0,1)=A^{-1}(0,0)=(0,0).$$
The original distance is $1$, while
$$\|(2,-1)-(0,0)\|=\sqrt5\ne1.$$
So $f_2$ also changes a distance.

(c) The colleague's conclusion is invalid: the composite being the identity only says that the two distortions cancel. It does not imply that each stage is an isometry.

For an affine map $g(y)=Cy+d$,
$$g(y_1)-g(y_2)=C(y_1-y_2),$$
so $d$ cancels and $g$ preserves all distances iff
$$C^TC=I,$$
i.e. the linear part is orthogonal.

Here
$$A^TA=\begin{bmatrix}1&2\\2&5\end{bmatrix}\ne I,$$
and
$$(A^{-1})^T A^{-1}=
\begin{bmatrix}1&-2\\-2&5\end{bmatrix}\ne I.$$
Both stages fail the condition.

(d) If both stages preserve distances, then $A$ and $A^{-1}$ must both be orthogonal. Equivalently, $A$ itself must be orthogonal. The given shear matrix is not orthogonal, so it is not acceptable.

## Rubric (10 points)

| Criterion | Points |
|---|---:|
| Composite computation and identity conclusion | 2 |
| Two valid counterexample pairs, one for f1 and one for f2, with distance calculations | 4 |
| Correct condition C^T C = I; checks both linear parts; explains the logical error | 3 |
| Correct condition on A for both stages to preserve distance and rejects the given A | 1 |

## Common errors

- Concludes that both stages preserve distances because the composite is the identity.
- Includes the translation b in a distance and gets a false difference.
- Writes the condition as 'A is invertible' or 'det A = 1' instead of A^T A = I.
- Checks only A and forgets the inverse linear part A^{-1}.
- Gives only the pair from the parent question and does not check f2.

## Teacher notes

Paper exam only. Do not display the original L01-P4 statement or solution. The student may be told only that this is a follow-up to L01-P4. The shear was changed from the parent so the parent's numerical witness cannot be copied; the condition C^T C = I and the translation cancellation are the parent's core. The composite identity is a deliberate trap.

## Link to parent

- Preserved core: For an affine map, the translation cancels in a difference of two points; distance distortion is controlled by the linear part; preservation of all distances is equivalent to C^T C = I.
- Changed dimension: object/method: move to a two-stage pipeline with a different shear, an inverse, and a composite map
- Why the parent is needed: A student who only remembers the parent's condition A^T A = I must still apply it to a different shear, its inverse, and a composite map; the composite identity is a trap that does not prove either stage is an isometry.
- Anti-copy: The parent has one map with a different shear; this item uses a different shear and requires two counterexample pairs, the composite, the inverse linear part, and a responsibility judgment. The parent final answer cannot be copied.
