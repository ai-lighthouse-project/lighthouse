// A test's stand-in context service, as the plugins' tests had it before step 22.2 (`request(op, body)`), taking a
// plugin's typed calls (lighthouse/agents/execution/model_calls/reach.ts's Context): each made `request(op, body)`, its `group`
// named `gatherer`, as the bodies of before.

export function typed<T extends object>(stand: T): T & Record<string, any> {
	return new Proxy(stand, {
		get(target, prop, receiver) {
			if (typeof prop !== "string" || prop === "then" || prop in target) return Reflect.get(target, prop, receiver);
			return async (args: Record<string, unknown> = {}) => {
				const { group, ...rest } = args;
				return (target as any).request(prop, { gatherer: group, ...rest });
			};
		},
	}) as T & Record<string, any>;
}
