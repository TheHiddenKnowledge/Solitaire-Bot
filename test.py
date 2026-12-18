import solitaire
import solitairesolver

GAME = solitaire.Solitaire()
PARAMS = solitairesolver.SolverParams(linear_decay=True)
SOLVER = solitairesolver.SolitaireSolver(GAME, PARAMS)

SOLVER.train_dqn(10000, 8000)