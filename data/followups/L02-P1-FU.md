# L02-P1-FU — 合法度量与反向排序

| 项 | 值 |
|---|---|
| Parent | L02-P1 — Can an error score define a genuine geometry? |
| Relation | follow_up |
| Chapter | L02 |
| Format | Paper exam; no AI interaction; original question not shown |
| Expected time | 12 min |
| Points | 10 |
| Status | draft (teacher review required) |
| New nodes / theorems | none / none |
| Difficulty delta | +0.5 |

## Question (student paper)

**Follow-up to L02-P1.** A prediction team measures a two-dimensional error $e=(e_1,e_2)$ with
$$s_\rho(e)=\sqrt{e^T M_\rho e},\qquad
M_\rho=\begin{bmatrix}1&\rho\\ \rho&1\end{bmatrix},\quad \rho\in\mathbb R.$$
Two candidate models have error vectors
$$e_A=(1,1),\qquad e_B=(1.5,0).$$

(a) Determine all real $\rho$ for which $s_\rho$ is a norm. Justify briefly.

(b) Among the values of $\rho$ from part (a), determine all $\rho$ for which model A has a strictly smaller score than model B. Show the inequality you solve.

(c) The team's business rule requires $\rho\in[0.5,0.8]$. Can model A be strictly better than model B under this rule? Explain.

(d) Now ignore the business rule. Give one valid $\rho$ for which model A is better, and use the cross term to explain why the sign of $\rho$ changes the ranking.

**Instructions.** Answer all four parts. Show enough working to justify the ranges and the ranking; a bare final answer receives limited credit.

## Answer key

(a) Completing the square,
$$e^T M_\rho e=e_1^2+2\rho e_1e_2+e_2^2=(e_1+\rho e_2)^2+(1-\rho^2)e_2^2.$$
The matrix is positive definite exactly when $1-\rho^2>0$, i.e. $|\rho|<1$. Since $M_\rho$ is symmetric, this is exactly the condition for $s_\rho$ to be a norm.

(b) Compare squared scores:
$$s_\rho(e_A)^2=2+2\rho,\qquad s_\rho(e_B)^2=2.25.$$
Because both sides are non-negative, A scores strictly better iff
$$2+2\rho<2.25\iff \rho<\frac18.$$
Together with (a), this gives
$$-1<\rho<\frac18.$$

(c) The interval $[0.5,0.8]$ has no overlap with $(-1,0.125)$. Therefore, whenever the business rule holds, model B is strictly better; A cannot be strictly better.

(d) One valid choice is $\rho=0$: then $s_0(e_A)=\sqrt2\approx1.414<1.5=s_0(e_B)$, so A is better. The score of $e_A$ contains the cross term $2\rho e_1e_2=2\rho$, while the score of $e_B$ has no cross term because its second component is zero. Thus increasing $\rho$ raises A's score relative to B; negative $\rho$ lowers A's score relative to B. The sign of $\rho$ controls the direction of the ranking change.

## Rubric (10 points)

| Criterion | Points |
|---|---:|
| Positive-definiteness and norm condition: derives abs(rho) < 1 and explains why | 3 |
| A-better inequality: writes both squared scores and obtains rho < 1/8, with the validity restriction | 3 |
| Business-range comparison: says correctly that there is no overlap and A cannot be better | 2 |
| Valid example and cross-term explanation: gives one rho in (-1, 1/8) and explains why the sign of rho matters | 2 |

## Common errors

- Only writes abs(rho) < 1 and does not compare the two models.
- Solves rho < 1/8 but forgets the validity restriction abs(rho) < 1.
- Says A is better somewhere in [0.5, 0.8].
- Omits the factor 2 in the cross term 2 rho e1 e2 or compares scores without squaring correctly.

## Teacher notes

Paper exam only. Do not display the original L02-P1 statement or solution. The student may be told only that this is a follow-up to L02-P1. The data restated here are the minimum needed to make the item self-contained. The intended answer uses the same positive-definiteness and ranking logic as P4, but the required direction is reversed.

## Link to parent

- Preserved core: A quadratic error score is a norm only when its symmetric matrix is positive definite; the ranking of two error vectors is controlled by the cross term and by the sign/size of rho.
- Changed dimension: objective/constraint: reverse the required ranking and separate mathematical validity from the business range
- Why the parent is needed: A student who only memorized the parent's value rho=0.6 and 'B is better' cannot answer. The student must derive the positive-definiteness condition and solve a new inequality in rho using the same quadratic forms.
- Anti-copy: The parent final answer is not reusable. The student must produce a valid rho range, a strictly-better inequality, and a cross-term explanation; copying the parent scores or the single value rho=0.6 fails.
