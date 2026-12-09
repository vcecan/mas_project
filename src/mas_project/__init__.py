import argparse


def main() -> None:
    from mas_project.model import LoadBalancingModel, print_run

    parser = argparse.ArgumentParser(description="Multi-agent load balancing")
    parser.add_argument("--tasks", type=int, default=40)
    parser.add_argument("--processors", type=int, default=6)
    parser.add_argument("--strategy", choices=["random", "queue", "cfp", "cfp_helpers"], default="cfp_helpers")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    print_run(LoadBalancingModel(n_processors=args.processors, n_tasks=args.tasks, strategy=args.strategy,
                                 seed=args.seed))
