## @file solitairesolver.py
# @brief Implements an AI model for playing solitaire.

import torch
import torch.nn as nn
import torch.optim as optim
from dataclasses import dataclass
from collections import deque
import random
import pandas as pd
import numpy as np

## @class SolitaireNet
# @brief Neural net module for playing solitaire.
class SolitaireNet(nn.Module):
    ## @param input_size Input layer size
    # @param hidden_size Hidden layer size
    # @param output_size Output layer size
    # @return Neural net object
    def __init__(self, input_size, hidden_size, output_size):
        super(SolitaireNet, self).__init__()
        self.fc1 = nn.Linear(input_size, hidden_size)
        self.fc2 = nn.Linear(hidden_size, hidden_size)
        self.fc3 = nn.Linear(hidden_size, output_size)

    ## @brief Performs a forward pass.
    # @param layer Input layer values
    # @return Output layer values
    def forward(self, layer):
        layer = torch.relu(self.fc1(layer))
        layer = torch.relu(self.fc2(layer))
        layer = torch.relu(self.fc2(layer))
        layer = self.fc3(layer)
        return layer

## @class SolverParams
# @brief Structure used for defining solver parameters.
@dataclass(frozen=True)
class SolverParams:
    memory_size: int = 100000
    batch_size: int = 512
    tau: float = .001
    q_learn_freq: int = 25
    total_moves_limit: int = 200
    stock_move_limit: int = 200
    gamma: float = .95
    epsilon_start: int = 1
    epsilon_end: float = .01
    linear_decay: bool = False
    learning_rate: float = .0001
    hidden_layer_size: int = 512

    def __post_init__(self):
        if self.memory_size <= 0:
            raise ValueError('Memory size must be greater than 0.')
        if self.batch_size <= 0:
            raise ValueError('Batch size must be greater than 0.')
        if self.tau <= 0 or self.tau > 1:
            raise ValueError('Tau must be between 0 and 1.')
        if self.q_learn_freq <= 0:
            raise ValueError('Learning frequency must be greater than 0.')
        if self.q_learn_freq > self.total_moves_limit:
            raise ValueError('Learning frequency cannot be greater than total moves limit.')
        if self.total_moves_limit <= 0:
            raise ValueError('Total moves limit must be greater than 0.')
        if self.stock_move_limit <= 0:
            raise ValueError('Stock move limit must be greater than 0.')
        if self.stock_move_limit > self.total_moves_limit:
            raise ValueError('Stock move limit cannot be greater than total moves limit.')
        if self.gamma <= 0 or self.gamma > 1:
            raise ValueError('Gamma must be between 0 and 1.')
        if self.epsilon_start < 0 or self.epsilon_start > 1:
            raise ValueError('Epsilon start must be greater than or equal to 0 and '
                       'less than 1.')
        if self.epsilon_end < 0 or self.epsilon_end > 1:
            raise ValueError('Epsilon end must be greater than or equal to 0 and '
                       'less than 1.')
        if self.epsilon_end > self.epsilon_start:
            raise ValueError('Epsilon end cannot be greater than epsilon start.')
        if self.learning_rate <= 0 or self.learning_rate > 1:
            raise ValueError('Learning rate must be between 0 and 1.')
        if self.hidden_layer_size <= 0:
            raise ValueError('Hidden layer size must be greater than 0.')

## @class SolitaireSolver
# @brief Contains functions for training and running the neural net.
class SolitaireSolver:
    ## @param game Game instance object
    # @param params Solver parameters object
    # @param metric_mode Tracks and saves training performance data if true
    # @param save_results Saves the trained neural net if true
    # @return Solitaire solver object
    def __init__(self, game, params,
                 metric_mode=False, save_results=True):
        ## @brief Game instance object
        # @hideinitializer
        self.__game = game
        ## @brief Solver parameters object
        # @hideinitializer
        self.__params = params
        ## @brief Tracks and saves training performance data if true
        # @hideinitializer
        self.__metric_mode = metric_mode
        ## @brief Saves the trained neural net if true
        # @hideinitializer
        self.__save_results = save_results
        ## @brief Memory for storing game data used during training
        # @hideinitializer
        self.__memory = deque(maxlen = params.memory_size)
        ## @brief Input size of each neural nets
        # @hideinitializer
        self.__input_size = (2 * 7 * 20) + (2 * 5)
        ## @brief Output size of combined neural nets
        # @hideinitializer
        self.__output_size = 6
        input_sizes = [self.__input_size, self.__input_size, self.__input_size,
                       self.__input_size, self.__input_size, self.__input_size]
        output_sizes = [6, 5, 14,
                        6, 5, 14]
        ## @brief Device used by neural nets
        self.__device = torch.device('cuda' if torch.cuda.is_available() else
                                     'cpu')
        ## @brief Policy neural nets
        # @hideinitializer
        self.__policy_nets = []
        ## @brief Target neural nets (used for Q-learning stability)
        # @hideinitializer
        self.__target_nets = []
        ## @brief Optimizers used to train neural nets
        # @hideinitializer
        self.__optimizers = []
        for a in range(self.__output_size):
            self.__policy_nets.append(
                SolitaireNet(input_sizes[a], self.__params.hidden_layer_size,
                           output_sizes[a]).to(self.__device))
            self.__target_nets.append(
                SolitaireNet(input_sizes[a], self.__params.hidden_layer_size,
                            output_sizes[a]).to(self.__device))
            self.__target_nets[a].load_state_dict(
                self.__policy_nets[a].state_dict())
            self.__target_nets[a].eval()
            self.__optimizers.append(
                optim.Adam(self.__policy_nets[a].parameters(),
                                lr = self.__params.learning_rate))
        ## @brief Object used to calculate loss for gradient descent
        # @hideinitializer
        self.__loss = nn.MSELoss()
        if not self.__load_nets():
            print('No saved neural net present.')
        self.__scaler = torch.amp.GradScaler("cuda")

    ## @brief Saves the neural net to file.
    # @return None
    def __save_nets(self):
        for a in range(len(self.__policy_nets)):
            torch.save(self.__policy_nets[a].state_dict(),
                       'data/solver_net_' + str(a) + '.pt')

    ## @brief Loads the neural net from file.
    # @return True if the file exists
    def __load_nets(self):
        try:
            for a in range(len(self.__policy_nets)):
                self.__policy_nets[a].load_state_dict(torch.load(
                    'data/solver_net_' + str(a) + '.pt'))
                self.__target_nets[a].load_state_dict(
                    self.__policy_nets[a].state_dict())
            return True
        except FileNotFoundError:
            return False

    ## @brief Gets the current game state.
    # @return Game state array
    def __get_state(self):
        game_state = []
        for a in range(len(self.__game.tableau)):
            for b in range(len(self.__game.tableau[a])):
                card_idx = self.__game.tableau[a][b]
                if card_idx >= 0:
                    if self.__game.cards[card_idx].flipped:
                        game_state.append(0)
                        game_state.append(0)
                    else:
                        game_state.append(self.__game.cards[card_idx].suit + 1)
                        game_state.append(self.__game.cards[card_idx].rank + 1)
                else:
                    game_state.append(0)
                    game_state.append(0)
        if self.__game.stock_idx >= 0:
            card_idx = self.__game.stock[self.__game.stock_idx]
            game_state.append(self.__game.cards[card_idx].suit + 1)
            game_state.append(self.__game.cards[card_idx].rank + 1)
        else:
            game_state.append(0)
            game_state.append(0)
        for a in range(len(self.__game.found_idxs)):
            card_idx = -1
            for b in range(len(self.__game.found_idxs[a])):
                if self.__game.found_idxs[a][b] >= 0:
                    card_idx = self.__game.found_idxs[a][b]
                else:
                    break
            if card_idx >= 0:
                game_state.append(self.__game.cards[card_idx].suit + 1)
                game_state.append(self.__game.cards[card_idx].rank + 1)
            else:
                game_state.append(0)
                game_state.append(0)
        return game_state

    ## @brief Reduces the action space to only the allowable actions.
    # @return Valid action space
    def __get_valid_actions(self):
        action_space = [[2, 0, 0, 0, 0, 0]]
        valid_tableau = []
        valid_piles = []
        for a in range(7):
            for b in range(20):
                card_idx = self.__game.tableau[a][b]
                card = self.__game.cards[card_idx]
                next_card_idx = -1
                if b < 19:
                    next_card_idx = self.__game.tableau[a][b + 1]
                if card_idx >= 0 and not card.flipped:
                    valid_tableau.append([card_idx, next_card_idx])
                if b == 0 and card_idx < 0:
                    valid_piles.append(a)
        found_ranks = []
        for a in range(4):
            rank = 0
            for b in range(13):
                if self.__game.found_idxs[a][b] < 0:
                    if b > 0:
                        rank = b - 1
                        break
            found_ranks.append(rank)
        for a in range(len(valid_tableau)):
            card_idx_1 = valid_tableau[a][0]
            card_1 = self.__game.cards[card_idx_1]
            next_card_idx_1 = valid_tableau[a][1]
            if next_card_idx_1 < 0:
                for b in range(len(valid_tableau)):
                    card_idx_2 = valid_tableau[b][0]
                    card_2 = self.__game.cards[card_idx_2]
                    if ((card_1.suit < 2 and card_2.suit >= 2) or
                            (card_1.suit >= 2 and card_2.suit < 2)):
                        if card_1.rank - card_2.rank == 1:
                            action_space.append(
                                [4, card_2.suit + 1, card_2.rank
                                 + 1, 4, card_1.suit + 1,
                                 card_1.rank + 1]
                            )
            if card_1.rank == 12:
                for b in range(len(valid_piles)):
                    pile_idx = valid_piles[b]
                    action_space.append(
                        [4, card_1.suit + 1, card_1.rank
                         + 1, 5, 0, pile_idx + 1]
                    )
                    break
            if self.__game.stock_idx >= 0 and next_card_idx_1 < 0:
                card_idx_2 = self.__game.stock[self.__game.stock_idx]
                card_2 = self.__game.cards[card_idx_2]
                if ((card_1.suit < 2 and card_2.suit >= 2) or
                        (card_1.suit >= 2 and card_2.suit < 2)):
                    if card_1.rank - card_2.rank == 1:
                        action_space.append(
                            [1, 0, 0,
                             4, card_1.suit + 1, card_1.rank + 1]
                        )
            for b in range(len(found_ranks)):
                rank = found_ranks[b]
                card_idx_2 = self.__game.found_idxs[b][rank]
                card_2 = self.__game.cards[card_idx_2]
                if card_idx_2 >= 0:
                    if card_1.suit == card_2.suit:
                        if (card_1.rank - card_2.rank == 1 and
                                next_card_idx_1 < 0):
                            action_space.append(
                                [4, card_1.suit + 1, card_1.rank + 1,
                                 3, b + 1, 0]
                            )
                            break
                    elif ((card_1.suit < 2 and card_2.suit >= 2) or
                          (card_1.suit >= 2 and card_2.suit < 2)):
                        if (card_1.rank - card_2.rank == 1 and
                                next_card_idx_1 < 0 and rank != 0):
                            action_space.append(
                                [3, b + 1, 0,
                                 4, card_1.suit + 1, card_1.rank + 1]
                            )
                            break
                else:
                    if card_1.rank == 0 and rank == 0:
                        action_space.append(
                            [4, card_1.suit + 1, card_1.rank + 1,
                             3, b + 1, 0]
                        )
                    break
        if self.__game.stock_idx >= 0:
            card_idx_1 = self.__game.stock[self.__game.stock_idx]
            card_1 = self.__game.cards[card_idx_1]
            if card_1.rank == 12:
                for a in range(len(valid_piles)):
                    pile_idx = valid_piles[a]
                    action_space.append(
                        [1, 0, 0, 5, 0, pile_idx + 1]
                    )
                    break
            for a in range(len(found_ranks)):
                rank = found_ranks[a]
                card_idx_2 = self.__game.found_idxs[a][rank]
                card_2 = self.__game.cards[card_idx_2]
                if card_idx_2 >= 0:
                    if card_1.suit == card_2.suit:
                        if card_1.rank - card_2.rank == 1:
                            action_space.append(
                                [1, 0, 0, 3, a + 1, 0]
                            )
                            break
                else:
                    if card_1.rank == 0 and rank == 0:
                        action_space.append(
                            [1, 0, 0, 3, a + 1, 0]
                        )
                        break
        return action_space

    ## @brief Gets the action to be taken based on the game state.
    # @param state Current game state
    # @param epsilon Current epsilon value
    # @return Tuple of action and boolean where true the model was used
    def __get_action(self, state, epsilon):
        if random.random() < epsilon:
            return random.choice(self.__get_valid_actions()), False
        else:
            with torch.no_grad():
                action = []
                tensor_state = torch.torch.as_tensor(np.asarray(state),
                                      dtype=torch.float32).unsqueeze(0).to(self.__device)
                for a in range(len(self.__policy_nets)):
                    q_values = self.__policy_nets[a](tensor_state)
                    action.append(q_values.argmax().item())
                return action, True

    ## @brief Formats the neural net output to be used in the game engine.
    # @param action Current action that was selected
    # @return None
    def __format_net_action(self, action):
        trans_action = action.copy()
        for a in range(len(trans_action)):
            trans_action[a] = int(trans_action[a])
        trans_action[1] -= 1
        trans_action[2] -= 1
        trans_action[4] -= 1
        trans_action[5] -= 1
        entity_names = ['none', 'stock_reveal', 'stock_hidden',
                        'foundation', 'tableau_card', 'tableau_pile']
        self.__game.src_entity[0] = entity_names[trans_action[0]]
        match self.__game.src_entity[0]:
            case 'foundation':
                self.__game.src_entity[1] = trans_action[1]
            case 'tableau_card':
                if trans_action[1] >= 0 and trans_action[2] >= 0:
                    card_idx = 13 * trans_action[1] + trans_action[2]
                    self.__game.src_entity[1] = card_idx
                else:
                    self.__game.src_entity[1] = -1
            case 'tableau_pile':
                self.__game.src_entity[1] = trans_action[2]
            case _:
                self.__game.src_entity[1] = trans_action[1]
        self.__game.dest_entity[0] = entity_names[trans_action[3]]
        match self.__game.dest_entity[0]:
            case 'foundation':
                self.__game.dest_entity[1] = trans_action[4]
            case 'tableau_card':
                if trans_action[4] >= 0 and trans_action[5] >= 0:
                    card_idx = 13 * trans_action[4] + trans_action[5]
                    self.__game.dest_entity[1] = card_idx
                else:
                    self.__game.dest_entity[1] = -1
            case 'tableau_pile':
                self.__game.dest_entity[1] = trans_action[5]
            case _:
                self.__game.dest_entity[1] = trans_action[4]

    ## @brief Gets the reward used to train the neural nets.
    # @return Tuple of reward and boolean of action validity
    def __get_reward(self):
        action_space = self.__get_valid_actions()
        prev_row = 0
        prev_col = 0
        if self.__game.src_entity[0] == 'tableau_card':
            for a in range(7):
                for b in range(20):
                    if self.__game.tableau[a][b] == self.__game.src_entity[1]:
                        prev_col = a
                        prev_row = b
        prev_stock_idx = 0
        if self.__game.src_entity[0] == 'stock_reveal':
            prev_stock_idx = self.__game.stock[self.__game.stock_idx]
        prev_found_idx = 0
        if self.__game.src_entity[0] == 'foundation':
            rank = 0
            for a in range(13):
                if self.__game.found_idxs[self.__game.src_entity[1]][a] < 0:
                    if a > 0:
                        rank = a - 1
                        break
            prev_found_idx = self.__game.found_idxs[self.__game.src_entity[1]][
                rank]
        if (self.__game.src_entity == ['stock_hidden', -1]
                and self.__game.dest_entity == ['none', -1]):
            self.__game.increment_stock()
            if len(action_space) > 1:
                reward = -1
            else:
                reward = 1
        elif self.__game.move_cards():
            if self.__game.card_flipped:
                reward = 1
            elif self.__game.dest_entity[0] == 'foundation':
                reward = 1
            elif self.__game.src_entity[0] == 'tableau_card':
                if prev_row != 0:
                    next_card_idx = self.__game.tableau[prev_col][prev_row - 1]
                    next_card = self.__game.cards[next_card_idx]
                    reward = -1
                    for a in range(4):
                        rank = 0
                        for b in range(13):
                            if self.__game.found_idxs[a][b] < 0:
                                if b > 0:
                                    rank = b - 1
                                    break
                        found_card_idx = self.__game.found_idxs[a][rank]
                        found_card = self.__game.cards[found_card_idx]
                        if found_card_idx >= 0:
                            if (next_card.suit == found_card.suit and
                                    next_card.rank - found_card.rank == 1):
                                reward = 1
                                break
                else:
                    reward = 1
                    card_idx = self.__game.tableau[prev_col][prev_row]
                    card = self.__game.cards[card_idx]
                    if card.rank == 12:
                        reward = -1
            elif self.__game.src_entity[0] == 'stock_reveal':
                prev_stock = self.__game.cards[prev_stock_idx]
                reward = 1
                for a in range(7):
                    for b in range(20):
                        tableau_card_idx = self.__game.tableau[a][b]
                        tableau_card = self.__game.cards[tableau_card_idx]
                        if tableau_card_idx >= 0:
                            if prev_stock.rank == 12:
                                if tableau_card.rank == 12:
                                    if b != 0 and self.__game.tableau[a][b
                                                                         - 1] == -1:
                                        reward = -1
                            else:
                                if (tableau_card.rank == prev_stock.rank and
                                        (prev_stock.suit >= 2 and
                                         tableau_card.suit >= 2) or
                                        (prev_stock.suit < 2 and
                                         tableau_card.suit < 2)):
                                    if b == 0:
                                        reward = -1
                                    elif self.__game.tableau[a][b - 1] == -1:
                                        reward = -1
            elif self.__game.src_entity[0] == 'foundation':
                prev_found = self.__game.cards[prev_found_idx]
                reward = -1
                for a in range(7):
                    for b in range(20):
                        tableau_card_idx = self.__game.tableau[a][b]
                        tableau_card = self.__game.cards[tableau_card_idx]
                        if tableau_card_idx >= 0:
                            if (prev_found.rank - tableau_card.rank == 1 and
                                    (prev_found.suit >= 2 and
                                     tableau_card.suit < 2) or
                                    (prev_found.suit >= 2 and
                                     tableau_card.suit < 2)):
                                if b == 0:
                                    reward = 1
                                elif self.__game.tableau[a][b - 1] == -1:
                                    reward = 1
            else:
                reward = -1
        else:
            return -1, False
        return reward, True

    ## @brief Advances the game using the selected action.
    # @param action Current action that was selected
    # @return Tuple of game variables to be added to replay memory
    def __step_game(self, action):
        state = self.__get_state()
        self.__format_net_action(action)
        reward, valid_move = self.__get_reward()
        if valid_move:
            self.__game.get_move_score()
        self.__game.run_game()
        next_state = self.__get_state()
        dones = self.__game.win
        return state, action, reward, next_state, dones

    ## @brief Performs the Q learning algorithm.
    # @return Average loss value
    def __q_learn(self):
        if len(self.__memory) < self.__params.batch_size:
            return 0
        minibatch = random.sample(self.__memory, self.__params.batch_size)
        states, actions, rewards, next_states, dones = zip(*minibatch)
        states = torch.as_tensor(np.asarray(states), dtype=torch.float32).to(self.__device)
        actions = torch.as_tensor(np.asarray(actions), dtype=torch.float32).to(self.__device)
        rewards = torch.torch.as_tensor(np.asarray(rewards),
                                        dtype=torch.float32).unsqueeze(1).to(self.__device)
        next_states = torch.as_tensor(np.asarray(next_states),
                                      dtype=torch.float32).to(self.__device)
        dones = torch.as_tensor(np.asarray(dones), dtype=torch.float32).unsqueeze(1).to(self.__device)
        loss_list = []
        for a in range(len(self.__policy_nets)):
            self.__optimizers[a].zero_grad()
            with torch.autocast(device_type='cuda', dtype=torch.float16):
                q_values = self.__policy_nets[a](states)
                indices = actions[:, a].unsqueeze(1).to(dtype=torch.int64)
                current_q = q_values.gather(1, indices)
                with torch.no_grad():
                    next_actions = self.__policy_nets[a](next_states)
                    next_indices = next_actions.argmax(dim=1, keepdim=True)
                    next_q = self.__target_nets[a](next_states).gather(1,
                                                                       next_indices)
                    target_q = rewards + (self.__params.gamma * next_q
                                          * (1 - dones))
                loss = self.__loss(current_q, target_q)
            self.__scaler.scale(loss).backward()
            self.__scaler.step(self.__optimizers[a])
            self.__scaler.update()
            loss_list.append(loss.item())
        return sum(loss_list) / len(loss_list)

    ## @brief Performs a soft update on the target neural nets.
    # @return None
    def __soft_update(self):
        for a in range(len(self.__policy_nets)):
            target_dict = self.__target_nets[a].state_dict()
            policy_dict = self.__policy_nets[a].state_dict()
            for key in target_dict.keys():
                target_dict[key] = (policy_dict[key] * self.__params.tau +
                                    target_dict[key] * (1 - self.__params.tau))
            self.__target_nets[a].load_state_dict(target_dict)

    ## @brief Trains the neural net using reinforcement learning.
    # @param max_episodes Number of episodes to train neural net for
    # @param explore_cutoff Episode count where exploration reaches a minimum
    # @return None
    def train_dqn(self, max_episodes, explore_cutoff):
        if max_episodes <= 0:
            raise ValueError('Max episodes must be greater than 0.')
        if explore_cutoff <= 0:
            raise ValueError('Exploration cutoff must be greater than 0.')
        if explore_cutoff > max_episodes:
            raise ValueError('Exploration cutoff cannot be greater than max '
                       'episodes.')
        if not self.__game.disable_render:
            raise ValueError('Disable render mode must be enabled.')
        if not self.__game.disable_clicks:
            raise ValueError('Disable clicks mode must be enabled.')
        episode_list = []
        loss_list = []
        reward_list = []
        score_list = []
        epsilon_list = []
        guess_list = []
        success_list = []
        fail_list = []
        if self.__params.linear_decay:
            epsilon_decay = (
                (self.__params.epsilon_start - self.__params.epsilon_end) /
                explore_cutoff
            )
        else:
            epsilon_decay = (
                (self.__params.epsilon_end / self.__params.epsilon_start) **
                (1 / explore_cutoff)
            )
        epsilon = self.__params.epsilon_start
        for episode in range(max_episodes):
            guess_count = 0
            success_count = 0
            fail_count = 0
            self.__game.reset_game()
            state = self.__get_state()
            total_reward = 0
            avg_loss_list = []
            stock_move_count = 0
            for move in range(self.__params.total_moves_limit):
                action, model_used = self.__get_action(state, epsilon)
                step_result = self.__step_game(action)
                if model_used:
                    if step_result[2] > 0:
                        success_count += 1
                    else:
                        fail_count += 1
                else:
                    guess_count += 1
                self.__memory.append(step_result)
                state = step_result[3]
                total_reward += step_result[2]
                if (self.__game.src_entity == ['stock_hidden', -1]
                    and self.__game.dest_entity == ['none', -1]):
                    stock_move_count += 1
                else:
                    stock_move_count = 0
                if (step_result[4] or stock_move_count ==
                        self.__params.stock_move_limit):
                    break
                if (move + 1) % self.__params.q_learn_freq == 0:
                    loss = self.__q_learn()
                    avg_loss_list.append(loss)
                    self.__soft_update()
            if epsilon > self.__params.epsilon_end:
                if self.__params.linear_decay:
                    epsilon -= epsilon_decay
                else:
                    epsilon *= epsilon_decay
            loss = 0
            if len(avg_loss_list) > 0:
                loss = sum(avg_loss_list) / len(avg_loss_list)
            if self.__metric_mode:
                episode_list.append(episode)
                loss_list.append(loss)
                reward_list.append(total_reward)
                score_list.append(self.__game.score)
                epsilon_list.append(epsilon)
                guess_list.append(guess_count)
                success_list.append(success_count)
                fail_list.append(fail_count)
            print(
                f"Episode: {episode}, "
                f"Loss: {loss:.3f}, "
                f"Reward: {total_reward:.3f}, "
                f"Score: {self.__game.score}, "
                f"Epsilon: {epsilon:.3f}, "
                f"Guess Count: {guess_count}, "
                f"Success Count: {success_count}, "
                f"Fail Count: {fail_count}"
            )
        if self.__metric_mode:
            data = {'Episode': episode_list, 'Loss': loss_list,
                    'Reward': reward_list, 'Score': score_list,
                    'Epsilon': epsilon_list,
                    'Guess': guess_list, 'Success': success_list,
                    'Fail': fail_list}
            df = pd.DataFrame(data)
            df.to_excel('metrics/results.xlsx', sheet_name='Results',
                        index=False)
        if self.__save_results:
            self.__save_nets()

    ## @brief Trains the neural net using reinforcement learning.
    # @param max_episodes Number of episodes to train neural net for
    # @param explore_cutoff Episode count where exploration reaches a minimum
    # @return None
    def run_solver(self, games_limit, moves_limit):
        if games_limit <=0:
            raise ValueError('Games limit must be greater than 0.')
        if moves_limit <= 0:
            raise ValueError('Moves limit must be greater than 0.')
        if self.__game.disable_render:
            raise ValueError('Disable render mode must not be enabled.')
        if not self.__game.disable_clicks:
            raise ValueError('Disable clicks mode must be enabled.')
        for a in range(games_limit):
            self.__game.reset_game()
            moves = 0
            for b in range(moves_limit):
                moves = b
                state = self.__get_state()
                action = self.__get_action(state, 0)[0]
                self.__format_net_action(action)
                if (self.__game.src_entity == ['stock_hidden', -1]
                        and self.__game.dest_entity == ['none', -1]):
                    self.__game.increment_stock()
                else:
                    self.__game.move_cards()
                self.__game.get_move_score()
                self.__game.run_game()
                self.__game.draw_game()
                if self.__game.win:
                    break
            print(
                f"Game: {a + 1}, "
                f"Score: {self.__game.score}, "
                f"Moves: {moves + 1}, "
                f"Win: {self.__game.win}"
            )