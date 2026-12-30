# Few-Shot Patterns

Use these examples as style anchors. Do not copy coordinates blindly; copy the construction strategy.

For new semantic v2 drawings use the executable [nine-point circle](../testdata/pedal.tsqx) and [reflection and second intersection](../testdata/reflections.tsqx) examples with upstream `tsqx -p` piped through `book/scripts/tsqx_theme.py --from-asy` (default palette `okabe-ito`). The examples below also work with stock v2 without a theme library.

## 1. Triangle and incircle

```tsqx
~triangle A B C
I NE = incenter A B C
D S = foot I B C
A--B--C--cycle
incircle A B C / blue
I--D / dashed
!assert(abs(dot(I-D,B-C))<1e-7);
```

## 2. Computed endpoints

```tsqx
~triangle A B C
A--B--C--cycle
(foot A B C)--(foot B C A) / linewidth(2)
```

## 3. Second intersections

```tsqx
C = dir 110
A = dir 200
B = dir 320
I N = incenter A B C
O S = circumcenter A I B
P W = second O A C
Q E = second O B C
CP O A / blue
C--A--B--cycle
A--P / dashed
B--Q / dashed
!assert(abs(P-A)>1e-6 && abs(Q-B)>1e-6);
!assert(abs(abs(P-O)-abs(A-O))<1e-7 && abs(abs(Q-O)-abs(B-O))<1e-7);
```

## 4. Perpendicular through the orthocenter

```tsqx
~triangle A B C
H S = orthocenter A B C
!pair pBH = H + rotate(90)*(B-H);
D W = extension A B H pBH
A--B--C--cycle
B--H--D / dashed
!assert(abs(dot(B-H,D-H))<1e-7);
```

## 5. Tangent-Circle Or Mixed TSQX/Asymptote Figure

Observed strategy:

- keep the main named construction in TSQX
- isolate hard geometry into small `!pair` or helper functions
- return to TSQX-style drawing commands for the main figure

Use this pattern for advanced olympiad-style diagrams where a pure TSQX encoding would become less readable than a hybrid approach.

## 6. Explicit Coordinates For Strict Constraint Satisfaction

Observed strategy:

- choose coordinates directly when exact problem constraints matter more than synthetic elegance
- annotate why those coordinates were chosen
- derive the remaining points from the stated conditions

Use this when the figure must satisfy algebraic constraints exactly and a synthetic construction would be harder to control.
