export const canOperate = (user) => ['rescuer', 'operator', 'admin'].includes(user?.role);
